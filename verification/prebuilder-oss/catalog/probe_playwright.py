"""Compare two authored offline listing pages with CHIRON and a hash-pinned M1 browser client."""

import argparse
import hashlib
import json
import os
import platform
import plistlib
import re
import subprocess
import sys
import tempfile
import time
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PINS = {
    "playwright-1.65.3-py3-none-macosx_11_0_arm64.whl": (
        48759625,
        "eace3b4f17ff65d44c2460b1abdbc01e8722b0680527ef6c0055ef2175b8947e",
    ),
    "greenlet-3.5.0-cp312-cp312-macosx_11_0_universal2.whl": (
        286228,
        "db2910d3c809444e0a20147361f343fe2798e106af8d9d8506f5305302655a9f",
    ),
}
PAGES = {
    "static": '<main><a href="/notices/101">장학금 신청</a></main>',
    "script": (
        "<main></main><script>const a=document.createElement('a');"
        "a.href='/notices/101';a.textContent='장학금 신청';"
        "document.querySelector('main').append(a)</script>"
    ),
}


def anchor_pairs(body):
    sys.path.insert(0, str(ROOT / "src"))
    from chiron.collectors.factory import AnchorReader

    reader = AnchorReader()
    reader.feed(body)
    reader.close()
    return [[a.url, a.title] for a in reader.anchors]


def probe(chrome):
    from playwright.sync_api import Error, sync_playwright

    results = {
        "status": "CLIENT_STARTED",
        "python": platform.python_version(),
        "macos": platform.mac_ver()[0],
        "machine": platform.machine(),
        "browser_version": plistlib.loads((chrome.parent.parent / "Info.plist").read_bytes())[
            "CFBundleShortVersionString"
        ],
        "fixtures": {
            kind: {
                "utf8_sha256": hashlib.sha256(body.encode()).hexdigest(),
                "static_reader": anchor_pairs(body),
            }
            for kind, body in PAGES.items()
        },
    }
    with sync_playwright() as client:
        started = time.perf_counter()
        try:
            browser = client.chromium.launch(
                executable_path=str(chrome),
                chromium_sandbox=True,
                headless=True,
                args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"],
                timeout=8000,
            )
        except Error as error:
            results["status"] = "BROWSER_LAUNCH_FAILED"
            detail = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
            lines = [
                re.sub(r"\[pid=\d+\]|\[\d+:\d+:\d+/[\d.]+:", "", line).strip()[:360]
                for line in detail.splitlines()
                if any(
                    word in line.lower()
                    for word in ("denied", "operation not permitted", "signal=", "errno", "fatal:")
                )
            ]
            results["driver_error"] = detail.splitlines()[0][:240]
            results["browser_diagnostics"] = list(dict.fromkeys(lines))[:8]
            results["launch_ms"] = round(1000 * (time.perf_counter() - started), 2)
            return results
        try:
            results["launch_ms"] = round(1000 * (time.perf_counter() - started), 2)
            context = browser.new_context(offline=True, service_workers="block")
            context.route("**/*", lambda route: route.abort())
            page = context.new_page()
            for kind, body in PAGES.items():
                started = time.perf_counter()
                page.set_content(body, wait_until="load", timeout=5000)
                pairs = anchor_pairs(page.content())
                results["fixtures"][kind]["rendered_reader"] = pairs
                results["fixtures"][kind]["render_and_read_ms"] = round(
                    1000 * (time.perf_counter() - started), 2
                )
            results["status"] = "BOTH_FIXTURES_RENDERED"
        finally:
            browser.close()
    return results


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--archives", type=Path)
    args.add_argument("--chrome", type=Path, required=True)
    args.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    opts = args.parse_args()
    chrome = opts.chrome.resolve(strict=True)
    if opts.worker:
        print(json.dumps(probe(chrome), ensure_ascii=False, indent=2))
        return
    if (
        platform.system() != "Darwin"
        or platform.machine() != "arm64"
        or sys.version_info[:2] != (3, 12)
    ):
        args.error("The pinned binary wheels require macOS arm64 with CPython 3.12")
    if opts.archives is None:
        args.error("--archives must point to previously reviewed wheels")
    archives = []
    for name, (size, sha) in PINS.items():
        path = (opts.archives / name).absolute()
        if (
            path.is_symlink()
            or path.stat().st_size != size
            or hashlib.sha256(path.read_bytes()).hexdigest() != sha
        ):
            raise ValueError(f"Distribution failed verification: {name}")
        archives.append(str(path))
    with tempfile.TemporaryDirectory(prefix="chiron-browser-probe-") as work:
        root = Path(work)
        env = {
            "PATH": os.defpath,
            "HOME": work,
            "CFFIXED_USER_HOME": work,
            "TMPDIR": work,
            "XDG_CONFIG_HOME": work,
            "XDG_CACHE_HOME": work,
            "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1",
        }
        runner = root / "venv/bin/python"
        venv.EnvBuilder(with_pip=True).create(root / "venv")
        subprocess.run(
            [
                str(runner),
                "-Im",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "install",
                "--no-index",
                "--no-deps",
                "--only-binary=:all:",
                *archives,
            ],
            cwd=work,
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        trial = subprocess.run(
            [str(runner), "-I", str(Path(__file__).resolve()), "--worker", "--chrome", str(chrome)],
            cwd=work,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    result = json.loads(trial.stdout)
    result["archive_sha256"] = {name: digest for name, (_, digest) in PINS.items()}
    result["greenlet_source"] = "https://pypi.org/pypi/greenlet/3.5.0/json"
    result["profile"] = "Temporary fresh browser profile; isolated HOME and temporary storage"
    result["network"] = (
        "Two inline authored fixtures; external DNS denied via browser host rules and background "
        "network disabled; offline context, blocked service workers and request abort if launch succeeds."
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
