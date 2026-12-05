"""Exercise the documented owner CLI in an isolated venv installed from the public wheel."""

import hashlib
import json
import os
import platform
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

import chiron
from chiron.application_render import readback

FIXTURE = Path(__file__).resolve().parents[1] / "final-client" / "portfolio.md"
NOTICE = """기업명: 합성 검증기업
모집 직무: 회귀 테스트 담당
주요 업무: 결제 API 회귀 테스트와 장애 재현
필수 자격: 서버 테스트 경력 2년 이상
"""


def exercise(root):
    if not Path(chiron.__file__).resolve().is_relative_to(Path(sysconfig.get_path("purelib"))):
        raise ValueError("Run with the installed release wheel")
    data = root / "data"
    notice = root / "notice.txt"
    notice.write_text(NOTICE, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "TZ"}}
    env.update(
        HOME=str(root), USERPROFILE=str(root), CHIRON_TOKEN_FILE=str(data / "local-owner.token")
    )

    def cli(*args):
        raw = subprocess.check_output(
            [sys.executable, "-I", "-m", "chiron", "--data-dir", str(data), *args],
            cwd=root,
            env=env,
            timeout=120,
            text=True,
        )
        return json.loads(raw)

    cli("local-init")
    cli("copilot", "import", str(FIXTURE), "--kind", "portfolio", "--source-id", "synth")
    facts = cli("copilot", "inventory")["facts"]
    if not facts:
        raise ValueError("Portfolio import produced no facts")
    for fact in facts:
        cli(
            "copilot",
            "review",
            fact["id"],
            "user_confirmed",
            "--expected-version",
            str(fact["version"]),
        )
    result = cli("copilot", "prepare", "--notice", str(notice), "--synthetic")
    if result != cli("copilot", "prepare", result["id"]):
        raise ValueError("Reopening the saved job changed the review")
    if result["eligibility"] != "NEEDS_VERIFICATION" or result["state"] != "VERIFICATION_REQUIRED":
        raise ValueError("Unverified career duration should require review")
    review = Path(result["review_file"])
    html = review.read_text(encoding="utf-8")
    expected = {
        (kind, fmt)
        for kind in ("resume", "cover_letter", "experience", "portfolio")
        for fmt in ("docx", "pdf")
    }
    files = {}
    for document in result["documents"]:
        path = Path(document["path"])
        raw = path.read_bytes()
        body = "".join(readback(path, data=raw).split())
        if not all(marker in body for marker in ("합성검증기업", "회귀테스트담당", "오류사례12건")):
            raise ValueError("Missing target or confirmed portfolio claim")
        if hashlib.sha256(raw).hexdigest() != document["sha256"] or path.as_uri() not in html:
            raise ValueError("File does not match the manifest or the review")
        files[document["kind"], document["format"]] = path
    if set(files) != expected or len(result["documents"]) != 8:
        raise ValueError("Expected four document types in two formats")
    protected = [data / "local-owner.token", data / "private.sqlite3", review, *files.values()]
    if any(p.stat().st_uid != os.getuid() or p.stat().st_mode & 0o077 for p in protected):
        raise ValueError("Expected owner-only access")
    return {
        "version": chiron.__version__,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "input": "synthetic_local_notice_and_portfolio",
        "confirmed_facts": len(facts),
        "application_state": result["state"],
        "eligibility": result["eligibility"],
        "verified_docx_and_pdf": len(files),
        "resume_matches": True,
        "checked_owner_only_paths": len(protected),
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="chiron-published-cli-") as temp:
        print(json.dumps(exercise(Path(temp).resolve()), indent=2))
