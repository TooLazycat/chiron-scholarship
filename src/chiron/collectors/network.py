"""Bounded HTTPS for operator-registered public origins."""

import http.client
import ipaddress
import re
import socket
import ssl
from collections import defaultdict
from contextlib import suppress
from dataclasses import dataclass
from queue import Empty, Queue
from threading import Lock, Thread, Timer
from time import monotonic, sleep
from urllib.parse import quote, urljoin, urlsplit

from ..core import ChironError, public_address, public_url

AGENT = "ProjectChiron"
MEDIA = {"text/html", "application/xhtml+xml"}
REDIRECTS = {301, 302, 303, 307, 308}


@dataclass(frozen=True, slots=True)
class Page:
    url: str
    html: str


def validate_destination(url: str, allowed_hosts: frozenset[str]) -> str:
    try:
        safe = public_url(url, https_only=True)
    except (ValueError, UnicodeError) as exc:
        raise ChironError("DESTINATION_DENIED", "URL is outside the HTTPS policy") from exc
    if urlsplit(safe).hostname not in allowed_hosts:
        raise ChironError("DESTINATION_DENIED", "HTTP destination is outside the approved hosts")
    return safe


def resolve_public(host: str, timeout: float) -> str:
    results: Queue = Queue(maxsize=1)

    def lookup() -> None:
        try:
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            results.put([item[4][0] for item in addresses])
        except OSError as exc:
            results.put(exc)

    Thread(target=lookup, daemon=True).start()
    try:
        addresses = results.get(timeout=timeout)
    except Empty as exc:
        raise ChironError("TIMEOUT", "Public DNS resolution exceeded its time allowance") from exc
    if isinstance(addresses, OSError) or not addresses:
        raise ChironError("DNS_ERROR", "Public DNS resolution failed")
    if any(not public_address(address) for address in addresses):
        raise ChironError("DESTINATION_DENIED", "DNS resolution included a non-public address")
    return sorted(set(addresses), key=lambda address: ipaddress.ip_address(address).version)[0]


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, pinned_ip: str, context, timeout: float):
        super().__init__(host, timeout=timeout, context=context)
        self._pinned_ip = pinned_ip
        self.active_socket = None

    def connect(self) -> None:
        connection = socket.create_connection((self._pinned_ip, 443), self.timeout)
        self.active_socket = connection
        try:
            self.sock = self._context.wrap_socket(connection, server_hostname=self.host)
            self.active_socket = self.sock
        except BaseException:
            connection.close()
            raise


def _percent(text: str) -> str:
    def normalize(match):
        byte = int(match[0][1:], 16)
        char = chr(byte)
        return char if char.isascii() and (char.isalnum() or char in "-._~") else match[0].upper()

    encoded = quote(text, safe="/:?&=+%~!()'*$,-._;@")
    return re.sub(r"%[0-9a-fA-F]{2}", normalize, encoded)


class Robots:
    def __init__(self, text: str):
        self.groups: list[tuple[list[str], list[tuple[str, bool]], float]] = []
        agents, rules, delay = [], [], 0.0
        has_directives = False
        for line in text.splitlines():
            name, _, value = line.partition("#")[0].partition(":")
            name, value = name.strip().lower(), value.strip()
            if name == "user-agent":
                if has_directives:
                    self.groups.append((agents, rules, delay))
                    agents, rules, delay, has_directives = [], [], 0.0, False
                if value:
                    agents.append(value.casefold())
            elif agents and name in {"allow", "disallow", "crawl-delay"}:
                has_directives = True
                if name == "crawl-delay":
                    try:
                        delay = max(delay, float(value))
                    except ValueError:
                        continue
                elif value.startswith("/"):
                    rules.append((_percent(value), name == "allow"))
        if agents:
            self.groups.append((agents, rules, delay))

    def allow(self, url: str) -> tuple[bool, float]:
        agent = AGENT.casefold()
        matching = [entry for entry in self.groups if agent in entry[0]]
        if not matching:
            matching = [entry for entry in self.groups if "*" in entry[0]]
        target = urlsplit(url)
        target_path = _percent(target.path + (f"?{target.query}" if target.query else ""))
        matches = []
        for _, rules, _ in matching:
            for pattern, allowed in rules:
                prefix = pattern.removesuffix("$")
                # Use literal segment matching for wildcards to avoid a regex backtracking path.
                parts = prefix.split("*")
                if len(parts) == 1:
                    applies = (
                        target_path == prefix
                        if pattern.endswith("$")
                        else (target_path.startswith(prefix))
                    )
                elif not target_path.startswith(parts[0]):
                    applies = False
                else:
                    end = parts[-1] if pattern.endswith("$") else ""
                    body_end = len(target_path) - len(end) if target_path.endswith(end) else -1
                    position = len(parts[0])
                    for part in parts[1:-1] if pattern.endswith("$") else parts[1:]:
                        index = target_path.find(part, position, body_end)
                        if index < 0:
                            position = body_end + 1
                            break
                        position = index + len(part)
                    applies = 0 <= position <= body_end and body_end >= 0
                if applies:
                    matches.append((len(pattern), allowed))
        delay = max((entry[2] for entry in matching), default=0.0)
        return (max(matches)[1] if matches else True), delay


class PublicHTTPS:
    def __init__(self, allowed_hosts: frozenset[str], *, seconds: float = 120, requests: int = 10):
        if not allowed_hosts or not 1 <= seconds <= 120 or not 1 <= requests <= 10:
            raise ValueError("Invalid host or request budget")
        self.hosts = allowed_hosts
        self.deadline = monotonic() + seconds
        self.remaining = requests
        self._robots: dict[str, Robots] = {}
        self._last: dict[str, float] = defaultdict(lambda: -10000.0)
        self._lock = Lock()
        self._context = ssl.create_default_context()

    def _time(self) -> float:
        seconds = self.deadline - monotonic()
        if seconds <= 0 or self.remaining < 0:
            raise ChironError("BUDGET", "The public read job exceeded its request or time budget")
        return min(8.0, seconds)

    def _request(self, url: str, delay: float) -> tuple[int, dict, bytes]:
        url = validate_destination(url, self.hosts)
        target = urlsplit(url)
        hostname = target.hostname
        wait = max(2.0, delay) - (monotonic() - self._last[hostname])
        if wait > 0:
            if wait >= self._time():
                raise ChironError("BUDGET", "The source wait time exceeds the remaining job budget")
            sleep(wait)
        self.remaining -= 1
        pinned = resolve_public(hostname, self._time())
        connection = PinnedHTTPS(hostname, pinned, self._context, self._time())

        def abort():
            if connection.active_socket is not None:
                with suppress(OSError):
                    connection.active_socket.shutdown(socket.SHUT_RDWR)

        timer = Timer(self._time(), abort)
        timer.daemon = True
        timer.start()
        try:
            location = quote(
                target.path + (f"?{target.query}" if target.query else ""),
                safe="/:?&=+%~!()'*$,-._;@",
            )
            self._last[hostname] = monotonic()
            connection.request(
                "GET",
                location,
                headers={
                    "User-Agent": f"{AGENT}/0.1",
                    "Accept-Encoding": "identity",
                },
            )
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            data = bytearray()
            if response.status == 200:
                if headers.get("content-encoding", "identity").lower() != "identity":
                    raise ChironError("INVALID_RESPONSE", "Unsupported content encoding")
                while len(data) <= 1_000_000:
                    timeout = self._time()
                    if connection.sock:
                        connection.sock.settimeout(timeout)
                    chunk = response.read1(65536)
                    if not chunk:
                        break
                    data.extend(chunk)
                if len(data) > 1_000_000:
                    raise ChironError("BODY_TOO_LARGE", "Response exceeds the one-megabyte cap")
            return response.status, headers, bytes(data)
        except TimeoutError as exc:
            raise ChironError("TIMEOUT", "Public request timed out") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise ChironError("HTTP_ERROR", "Public HTTPS connection failed") from exc
        finally:
            timer.cancel()
            connection.close()

    def _policy(self, url: str) -> tuple[bool, float]:
        hostname = urlsplit(url).netloc
        if hostname not in self._robots:
            try:
                code, headers, content = self._request(f"https://{hostname}/robots.txt", 0)
            except ChironError as exc:
                raise ChironError(
                    "ROBOTS_UNVERIFIED", "Could not confirm the source robots policy"
                ) from exc
            if code == 429:
                raise ChironError("RATE_LIMITED", "Rate limited; operator review before re-running")
            if code in {404, 410}:
                content = b""
            elif (
                code != 200
                or headers.get("content-type", "").split(";")[0].lower().strip() != "text/plain"
            ):
                raise ChironError("ROBOTS_UNVERIFIED", "Could not confirm the source robots policy")
            try:
                self._robots[hostname] = Robots(content.decode("utf-8-sig"))
            except UnicodeError as exc:
                raise ChironError(
                    "ROBOTS_UNVERIFIED", "Robots policy could not be decoded"
                ) from exc
        return self._robots[hostname].allow(url)

    def get(self, url: str) -> Page:
        with self._lock:
            current = url
            for _ in range(4):
                current = validate_destination(current, self.hosts)
                allowed, delay = self._policy(current)
                if not allowed:
                    raise ChironError(
                        "ROBOTS_DISALLOWED", "Source robots policy disallows this path"
                    )
                status, headers, content = self._request(current, delay)
                if status in REDIRECTS and headers.get("location"):
                    current = urljoin(current, headers["location"])
                    continue
                if status == 429:
                    raise ChironError(
                        "RATE_LIMITED", "Rate limited; operator review before re-running"
                    )
                if status in {401, 403}:
                    raise ChironError("BLOCKED", "Source returned an access restriction")
                if status in {404, 410}:
                    raise ChironError("NOT_FOUND", "Public page was not found")
                if status != 200:
                    raise ChironError("HTTP_ERROR", "Unexpected public HTTP status")
                mime, _, options = headers.get("content-type", "").partition(";")
                if mime.lower().strip() not in MEDIA:
                    raise ChironError("UNSUPPORTED", "Expected a static HTML response")
                match = re.search(r"charset\s*=\s*['\"]?([\w-]+)", options, re.I)
                charset = match[1].lower() if match else "utf-8-sig"
                if charset not in {"utf-8", "utf-8-sig", "euc-kr", "cp949", "us-ascii"}:
                    raise ChironError("UNSUPPORTED", "Unrecognized HTML character encoding")
                try:
                    return Page(current, content.decode(charset))
                except UnicodeError as exc:
                    raise ChironError("INVALID_RESPONSE", "HTML could not be decoded") from exc
            raise ChironError("REDIRECT_LIMIT", "Too many public HTTPS redirects")
