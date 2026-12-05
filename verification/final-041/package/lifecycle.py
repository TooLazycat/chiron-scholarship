"""배포 ZIP으로 격리된 macOS에 설치하고 개인 DB 이전과 이전 런타임 복귀를 확인한다."""

import argparse
import asyncio
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [
    str(ROOT / "benchmarks/qualification_readiness"),
    str(ROOT / "verification/copilot-040"),
]
import migration  # noqa: E402
from upgrade import contents, digest, extract_archive, require, snapshot  # noqa: E402

BASE_SHA = "48afe7629ca176fc3a0d6c5fd8c0f2b2ce9f0de3b0a54864bb0b95e9a56b75b4"
RC = "0.4.1rc1"


def installed_probe(mode, root):
    from chiron import __version__
    from chiron.application_copilot import ApplicationCopilot
    from chiron.service import Chiron

    if mode == "seed":
        require(__version__ == "0.4.0", "공개판에서만 원본을 작성합니다.")
        migration.seed(root)
    owner = (root / "owner.token").read_text().strip()
    engine = Chiron(root / "data")
    app = ApplicationCopilot(engine, owner)
    if mode == "seed":
        app.analyze("review")
        app.select("review")
        app.generate("review")
    packet = app.status("review")["packet"]
    files = {}
    for row in packet["files"]:
        path = Path(row["path"])
        require(not path.is_symlink() and not path.stat().st_mode & 0o077, "지원 파일 접근 권한")
        files[path.name] = digest(path)
    result = {"version": __version__, "files": files}
    require(len(files) == 8, "기존 지원서의 파일 수 불일치")
    if mode == "scopes":
        from chiron.qualification_access import set_qualification_access

        result["permissions"] = migration.check_permissions(root)
        require(all(result["permissions"].values()), "기존 읽기 및 쓰기 권한")
        result["mcp_before"] = asyncio.run(catalog(root, "writer", False))
        set_qualification_access(engine.memory, owner, "writer", "write")
        result["mcp_after"] = asyncio.run(catalog(root, "writer", True))
        result["mcp_reader"] = asyncio.run(catalog(root, "reader", False))
    return result


async def catalog(root, actor, granted):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-I", "-m", "chiron", "--data-dir", str(root / "data"), "mcp", "--personal"],
        env={"CHIRON_TOKEN_FILE": str(root / (actor + ".token"))},
    )
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        names = {s.name for s in (await session.list_tools()).tools}
        new = {
            "record_qualification",
            "list_qualification_records",
            "find_opportunities_by_readiness",
            "assess_opportunity_readiness",
            "update_opportunity_requirement",
        }
        require((names & new) == (new if granted else set()), "승인과 다른 MCP 도구 범위")
        if granted:
            row = await session.call_tool("list_qualification_records", {})
            require(
                not row.isError and row.structuredContent["records"] == [],
                "기존 쓰기 키로 승인 후 자격 이력 조회",
            )
        return sorted(names & new)


def lifecycle(root, baseline, candidate, pin, extras):
    home, data, prefix = (root / "home", root / "data", root / "runtime")
    (home / ".codex").mkdir(parents=True)
    env = {k: os.environ[k] for k in ("LANG", "PATH", "TZ") if k in os.environ}
    env.update(
        HOME=str(home),
        CODEX_HOME=str(home / ".codex"),
        PIP_NO_INDEX="1",
        PYTHONNOUSERSITE="1",
        PIP_CONFIG_FILE=os.devnull,
    )

    def run(*args, failure=False):
        p = subprocess.run(
            list(map(str, args)), cwd=root, env=env, timeout=360, capture_output=True, text=True
        )
        if failure:
            require(p.returncode != 0, "거절해야 하는 롤백이 실행됐습니다.")
            return json.loads(p.stderr or p.stdout)
        if p.returncode:
            raise RuntimeError(f"격리 시험 실패: {p.stderr[-700:] or p.stdout[-700:]}")
        return p.stdout

    public_probes = {}

    def install(scripts, action, bundle, sha, *, fresh=False):
        dst = root / "fresh" if fresh else prefix
        flags = (
            ["--data-dir", (root / "fresh-data" if fresh else data)] if action == "install" else []
        )
        output = json.loads(
            run(
                sys.executable,
                "-B",
                scripts / "install.py",
                action,
                "--scope",
                "user",
                "--client",
                "codex",
                "--prefix",
                dst,
                "--client-home",
                root / "fresh-home" if fresh else home,
                "--project-dir",
                root,
                "--source",
                bundle,
                "--sha256",
                sha,
                "--offline",
                "--yes",
                *flags,
            )
        )
        probe = output["public_mcp_probe"]
        require(
            probe["ok"]
            and probe["status"] == "passed"
            and probe["public_only"]
            and probe["reconnected"]
            and probe["same_notice_after_reconnect"]
            and len(probe["tools"]) == 7
            and probe["called_tools"] == probe["tools"],
            "설치된 stdio 공개 도구 호출 및 재연결",
        )
        public_probes["fresh" if fresh else action] = {
            key: probe[key]
            for key in (
                "protocol_version",
                "called_tools",
                "initialized_sessions",
                "unicode_query",
                "unicode_matches_in_first_page",
                "same_notice_after_reconnect",
            )
        }
        return output["state"]

    old, old_manifest = extract_archive(baseline, BASE_SHA, root / "old")
    new, new_manifest = extract_archive(candidate, pin, root / "new")
    prior = install(old, "install", baseline, BASE_SHA)
    python = prefix / "venv/bin/python"
    run(
        python,
        "-I",
        "-m",
        "pip",
        "--isolated",
        "install",
        "--no-index",
        "--require-hashes",
        "--find-links",
        extras,
        "-r",
        ROOT / "verification/copilot-040/dependencies/macos-arm64-cp314.lock",
    )

    def probe(mode):
        return json.loads(run(python, "-IB", __file__, "_probe", mode, root))

    old_files = probe("seed")["files"]
    original = contents(data / "private.sqlite3")
    public = snapshot(data)
    registered = (home / ".codex/config.toml").read_bytes()
    watched = [
        data,
        data / "private.sqlite3",
        *(root / (name + ".token") for name in ("owner", "reader", "writer")),
    ]
    modes = [p.stat().st_mode & 0o777 for p in watched]
    tokens = {p.name: digest(p) for p in watched if p.suffix == ".token"}
    active = install(new, "update", candidate, pin)
    require(
        active["version"] == RC and active["generation"] != prior["generation"], "런타임 업데이트"
    )
    require(
        digest(data / "private.sqlite3") == public["private_file_sha256"], "설치 중 개인 DB 쓰기"
    )

    def cli(*args):
        return json.loads(run(python, "-I", "-m", "chiron", "--data-dir", data, *args))

    backup = root / "pre-upgrade"
    latest = cli("local-migrate", backup)
    require(cli("local-verify-backup", backup)["ok"], "이전 백업 무결성")
    version, rows = contents(data / "private.sqlite3")
    require(version == latest["private_schema_version"] and original[0] < version, "스키마 이전")
    require(all(rows[k] == v for k, v in original[1].items()), "기존 개인 테이블·행 불일치")
    after = probe("scopes")
    require(
        after["files"] == old_files and after["version"] == RC, "포트폴리오 또는 지원 파일 손실"
    )
    require(
        modes == [p.stat().st_mode & 0o777 for p in watched]
        and tokens == {p.name: digest(p) for p in watched if p.suffix == ".token"},
        "권한 또는 키 변경",
    )
    current_public = snapshot(data)
    require(
        all(
            current_public[k] == public[k]
            for k in ("id_url_sha256", "observations", "observation_versions")
        ),
        "공개 공고 이력 변경",
    )

    def rollback(*, failure=False):
        return run(
            sys.executable,
            "-B",
            new / "install.py",
            "rollback",
            "--prefix",
            prefix,
            "--client-home",
            home,
            "--project-dir",
            root,
            "--yes",
            failure=failure,
        )

    error = rollback(failure=True)
    require("schema" in error["message"].lower(), "롤백 거절 원인이 예상과 다릅니다")
    restored = root / "restored"
    cli("local-restore-backup", backup, restored)
    newer = root / "newer-preserved"
    data.rename(newer)
    shutil.copytree(newer, data, ignore=shutil.ignore_patterns("*.sqlite3*"))
    for db in ("public.sqlite3", "private.sqlite3"):
        shutil.copy2(restored / db, data / db)
    require(contents(data / "private.sqlite3") == original, "복원한 원본 DB 불일치")
    rollback()
    old_again = probe("restored")
    require(
        old_again["version"] == "0.4.0" and old_again["files"] == old_files,
        "이전 런타임 복귀 및 기존 문서",
    )
    require((home / ".codex/config.toml").read_bytes() == registered, "Codex 등록 변경")
    (root / "fresh-home/.codex").mkdir(parents=True)
    fresh = install(new, "install", candidate, pin, fresh=True)
    require(
        fresh["version"] == RC and not (root / "fresh-data/private.sqlite3").exists(),
        "새 설치의 공개 전용 초기 상태",
    )
    return {
        "environment": {
            "macos": platform.mac_ver()[0],
            "arch": platform.machine(),
            "python": platform.python_version(),
        },
        "public_stdio_probes": public_probes,
        "candidate_commit": new_manifest["git_commit"],
        "candidate_sha256": pin,
        "baseline_commit": old_manifest["git_commit"],
        "baseline_sha256": BASE_SHA,
        "old_schema": original[0],
        "new_schema": version,
        "unchanged_private_tables": [len(original[1]), len(original[1])],
        "unchanged_file_modes": [len(modes), len(modes)],
        "unchanged_tokens": len(tokens),
        "preserved_application_files": len(old_files),
        "existing_permissions": after["permissions"],
        "qualification_mcp_tools_before_grant": after["mcp_before"],
        "qualification_mcp_tools_with_grant": after["mcp_after"],
        "reader_qualification_tools": after["mcp_reader"],
        "synthetic_public_data_preserved": True,
        "restored_old_generation_and_exact_original_database": True,
        "refused_incompatible_rollback": True,
        "copilot_files_read_after_rollback": True,
        "fresh_install_public_stdio": True,
        "offline": True,
    }


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "_probe":
        print(json.dumps(installed_probe(sys.argv[2], Path(sys.argv[3]))))
    else:
        p = argparse.ArgumentParser(description=__doc__)
        for name in ("baseline", "candidate", "extras"):
            p.add_argument("--" + name, type=Path, required=True)
        p.add_argument("--sha256", required=True)
        o = p.parse_args()
        with tempfile.TemporaryDirectory() as temporary:
            print(
                json.dumps(
                    lifecycle(
                        Path(temporary).resolve(),
                        o.baseline.resolve(),
                        o.candidate.resolve(),
                        o.sha256,
                        o.extras.resolve(),
                    ),
                    indent=2,
                    ensure_ascii=False,
                )
            )
