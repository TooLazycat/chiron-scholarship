import json
import re
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIRequestHandler, make_server

from .. import __version__
from ..core import ChironError

STATUS = {
    "UNAUTHORIZED": "401 Unauthorized",
    "NOT_FOUND": "404 Not Found",
    "CONFIRMATION_REQUIRED": "409 Conflict",
    "VERSION_CONFLICT": "409 Conflict",
    "DRAFT_CONFLICT": "409 Conflict",
    "BAD_REQUEST": "400 Bad Request",
    "LENGTH_LIMIT": "413 Content Too Large",
    "METHOD_NOT_ALLOWED": "405 Method Not Allowed",
    "UNSUPPORTED_MEDIA": "415 Unsupported Media Type",
    "HOST_DENIED": "403 Forbidden",
}
PERSONAL = re.compile(
    r"/v1/(experiences|applications|drafts)/([a-zA-Z0-9_.:-]{1,128})(?:/([a-zA-Z0-9_.:-]{1,128}))?\Z"
)
HOST = re.compile(r"(localhost|127\.0\.0\.1)(:\d{1,5})?\Z")


def _body(env) -> dict:
    count = int(env.get("CONTENT_LENGTH") or "0")
    if not 1 <= count <= 32768:
        raise ChironError("LENGTH_LIMIT", "Provide a JSON body of 1–32768 bytes")
    if env.get("CONTENT_TYPE", "").partition(";")[0].strip().lower() != "application/json":
        raise ChironError("UNSUPPORTED_MEDIA", "Expected application/json")
    raw = env["wsgi.input"].read(count)
    if len(raw) != count:
        raise ValueError("Incomplete request body")
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Expected one JSON object")
    return value


def _parameters(env, fields: set[str]) -> dict:
    query = parse_qs(env.get("QUERY_STRING", ""), keep_blank_values=True, max_num_fields=8)
    if query.keys() - fields or any(len(items) != 1 for items in query.values()):
        raise ValueError("Unsupported query parameters")
    return {
        key: int(values[0]) if key in {"limit", "offset"} else values[0]
        for key, values in query.items()
    }


def _token(env) -> str:
    scheme, _, token = env.get("HTTP_AUTHORIZATION", "").partition(" ")
    if scheme.casefold() != "bearer" or not token:
        raise ChironError("UNAUTHORIZED", "A valid session token is required")
    return token


def _route(chiron, env) -> dict:
    method, path = env["REQUEST_METHOD"], env["PATH_INFO"].rstrip("/") or "/"
    if method == "GET" and path == "/health":
        return {"status": "ok", "version": __version__}
    if method == "GET" and path == "/v1/opportunities":
        filters = _parameters(
            env, {"keyword", "category", "source_id", "limit", "offset", "title_match"}
        )
        return chiron.public.search(**filters)
    if method == "GET" and path.startswith("/v1/opportunities/"):
        key, _, section = path.removeprefix("/v1/opportunities/").partition("/")
        if section in {"history", "evidence"}:
            value = chiron.public.get(key, history=section == "history")
            field = "versions" if section == "history" else "evidence"
            return {"id": key, field: value[field]}
        if not section:
            return chiron.public.get(key)
        raise ChironError("NOT_FOUND", "Opportunity section not found")
    if method == "GET" and path == "/v1/sources":
        return chiron.public.list_sources(**_parameters(env, {"limit", "offset"}))
    if method == "GET" and path.startswith("/v1/sources/"):
        return chiron.public.source_status(
            path.removeprefix("/v1/sources/"), **_parameters(env, {"limit"})
        )
    if method == "GET" and path == "/v1/coverage":
        return chiron.public.coverage()
    if not (
        path
        in {
            "/v1/profile",
            "/v1/experiences",
            "/v1/recommendations",
            "/v1/account",
            "/v1/account/export",
        }
        or PERSONAL.fullmatch(path)
    ):
        raise ChironError("NOT_FOUND", "Route not found")
    token = _token(env)
    memory = chiron.memory
    if path == "/v1/profile":
        if method == "GET":
            return memory.read(token)
        if method == "PUT":
            fields = _body(env)
            version = fields.pop("expected_version", None)
            return memory.put_profile(token, fields, version)
    elif path == "/v1/experiences" and method == "POST":
        return memory.put_experience(token, _body(env))
    elif path == "/v1/recommendations" and method == "GET":
        return chiron.recommendations(
            token, **_parameters(env, {"limit", "mode", "category", "keyword", "after_id"})
        )
    elif path == "/v1/account/export" and method == "GET":
        return memory.export(token)
    elif path == "/v1/account" and method == "DELETE":
        return memory.delete_account(token)
    if match := PERSONAL.fullmatch(path):
        resource, key, action = match.groups()
        if resource == "experiences" and action is None:
            if method == "PUT":
                fields = _body(env)
                version = fields.pop("expected_version", None)
                return memory.put_experience(token, fields, key=key, expected_version=version)
            if method == "DELETE":
                return memory.delete_experience(token, key)
        if resource == "applications":
            if action is None and method == "GET":
                return chiron.application(token, key)
            if action is None and method == "PUT":
                return chiron.mark_application(token, key, **_body(env))
            if action == "events" and method == "PUT":
                return chiron.put_event(token, key, _body(env))
        if resource == "drafts" and method == "POST":
            if action is None:
                return chiron.prepare(token, key, **_body(env))
            approval = _body(env)
            if set(approval) != {"approve"} or approval["approve"] is not True:
                raise ChironError("CONFIRMATION_REQUIRED", "Confirm the draft approval")
            return chiron.approve_draft(token, key, action)
    raise ChironError("METHOD_NOT_ALLOWED", "Unsupported method or action")


def create_app(chiron):
    def app(env, start_response):
        host = env.get("HTTP_HOST", "localhost")
        origin = env.get("HTTP_ORIGIN")
        try:
            if not HOST.fullmatch(host) or (origin and origin != f"http://{host}"):
                raise ChironError("HOST_DENIED", "The development API accepts loopback requests")
            value = _route(chiron, env)
            status = "200 OK"
        except ChironError as exc:
            status = STATUS.get(exc.code, "500 Internal Server Error")
            value = {"error": exc.code, "message": str(exc)}
        except (ValueError, KeyError, TypeError, AttributeError, UnicodeError):
            status, value = (
                STATUS["BAD_REQUEST"],
                {"error": "BAD_REQUEST", "message": "Invalid request fields"},
            )
        content = json.dumps(value, ensure_ascii=False).encode("utf-8")
        start_response(
            status,
            [
                ("Content-Type", "application/json; charset=utf-8"),
                ("Content-Length", str(len(content))),
                ("Cache-Control", "no-store"),
                ("X-Content-Type-Options", "nosniff"),
            ],
        )
        return [content]

    return app


class QuietRequestHandler(WSGIRequestHandler):
    def log_message(self, *args):
        return None


def serve(chiron, port: int) -> None:
    with make_server(
        "127.0.0.1", port, create_app(chiron), handler_class=QuietRequestHandler
    ) as server:
        server.serve_forever()
