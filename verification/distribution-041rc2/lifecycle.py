"""격리된 OS 사용자 경로에 검증된 ZIP을 설치해 DB 이전, MCP 권한 및 롤백을 확인한다."""

import argparse
import asyncio
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "verification/final-041/package"))
from lifecycle import (  # noqa: E402
    BASE_SHA,
    catalog,
    contents,
    digest,
    extract_archive,
    migration,
    require,
    snapshot,
)

RC = "0.4.1rc2"
PUBLIC = {
    "get_coverage",
    "get_opportunity",
    "get_opportunity_evidence",
    "get_opportunity_history",
    "get_source_status",
    "list_sources",
    "search_opportunities",
}


def product_probe(mode, root, prefix, generation, version):
    import chiron
    from chiron.application_copilot import ApplicationCopilot
    from chiron.service import Chiron

    origin = Path(chiron.__file__).resolve()
    package = metadata.distribution("project-chiron")
    require(
        origin.is_relative_to(prefix / "generations" / generation / "env")
        and origin == Path(package.locate_file("chiron/__init__.py")).resolve()
        and package.version == chiron.__version__ == version,
        "설치된 세대의 제품과 배포 메타데이터 불일치",
    )
    if mode == "seed":
        migration.seed(root)
    engine = Chiron(root / "data")
    owner = (root / "owner.token").read_text(encoding="ascii").strip()
    app = ApplicationCopilot(engine, owner)
    if mode == "seed":
        app.analyze("review")
        app.select("review")
    application = app.status("review")
    result = {
        "installed_version": version,
        "installed_origin_in_generation": True,
        "application": [application["id"], application["recorded_state"], application["version"]],
        "portfolio_sha256": digest(root / "portfolio.md"),
    }
    if mode == "scopes":
        from chiron.qualification_access import set_qualification_access

        result["existing_permissions"] = migration.check_permissions(root)
        require(all(result["existing_permissions"].values()), "기존 계정 또는 권한 손실")
        result["writer_before"] = asyncio.run(catalog(root, "writer", False))
        set_qualification_access(engine.memory, owner, "writer", "write")
        result["writer_after"] = asyncio.run(catalog(root, "writer", True))
        result["reader_after"] = asyncio.run(catalog(root, "reader", False))
    return result


def window_permissions(paths):
    # Get-Acl 결과의 실제 SID는 영수증에 저장하지 않는다.
    script = r"""
$ErrorActionPreference='Stop'
$owners=@([System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544')
$allowed=$owners + @('S-1-3-4')
$rows=foreach ($p in (ConvertFrom-Json $env:CHIRON_QA_PATHS)) {
  $acl=Get-Acl -LiteralPath $p
  $owner=$acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value
  if ($owners -notcontains $owner) {
    throw '예상 밖의 파일 소유자'
  }
  $rules=@($acl.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier]) |
    Where-Object { $_.AccessControlType -eq 'Allow' })
  if (!$rules.Count -or @($rules | Where-Object { $allowed -notcontains $_.IdentityReference.Value }).Count) {
    throw '예상 밖의 파일 접근 권한'
  }
  $owner + ' ' + $acl.GetSecurityDescriptorSddlForm([System.Security.AccessControl.AccessControlSections]::Access)
}
ConvertTo-Json -InputObject @($rows) -Compress
"""
    executable = Path(os.environ["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-Command", script],
        env=os.environ | {"CHIRON_QA_PATHS": json.dumps([str(path) for path in paths])},
        check=True,
        capture_output=True,
        timeout=30,
    )
    rows = json.loads(result.stdout)
    require(len(rows) == len(paths), "DACL 비교 파일 수 불일치")
    return rows


def permissions(paths):
    if os.name == "nt":
        return window_permissions(paths)
    modes = [stat.S_IMODE(path.stat().st_mode) for path in paths]
    require(all((mode & 0o077) == 0 for mode in modes), "다른 사용자에게 개인 파일 권한이 부여됨")
    return modes


def check_public(probe):
    require(
        probe["ok"]
        and probe["status"] == "passed"
        and probe["public_only"]
        and set(probe["tools"]) == set(probe["called_tools"]) == PUBLIC
        and probe["initialized_sessions"] == 2
        and probe["reconnected"]
        and probe["same_notice_after_reconnect"],
        "설치된 공개 MCP 연결 및 7개 도구 검사",
    )
    return {
        key: probe[key]
        for key in (
            "protocol_version",
            "called_tools",
            "initialized_sessions",
            "same_notice_after_reconnect",
            "unicode_query",
            "unicode_matches_in_first_page",
        )
    }


def exercise(args, root):
    base, base_manifest = extract_archive(args.baseline, BASE_SHA, root / "old")
    rc, manifest = extract_archive(args.candidate, args.sha256, root / "new")
    require(manifest["git_commit"] == args.commit, "후보 ZIP의 패키지 소스 SHA 불일치")
    require(digest(args.wheelhouse / "requirements.lock") == args.lock_sha256, "의존성 잠금 해시")
    home, prefix, data = root / "home", root / "runtime", root / "data"
    fresh_home, fresh_prefix, fresh_data = root / "fresh-home", root / "fresh", root / "fresh-data"
    for path in (home / ".codex", fresh_home / ".codex", root / "tmp"):
        path.mkdir(parents=True)
    keep = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE", "LANG", "TZ"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    for key in ("TMP", "TEMP", "TMPDIR"):
        env[key] = str(root / "tmp")
    for key, part in (
        ("HOME", ""),
        ("USERPROFILE", ""),
        ("CODEX_HOME", ".codex"),
        ("APPDATA", "Roaming"),
        ("LOCALAPPDATA", "Local"),
        ("XDG_CONFIG_HOME", "config"),
        ("XDG_DATA_HOME", "data"),
    ):
        env[key] = str(home / part)
    env.update(
        PIP_NO_INDEX="1",
        PIP_CONFIG_FILE=os.devnull,
        PYTHONNOUSERSITE="1",
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
    )

    def call(*command, denied=False):
        result = subprocess.run(
            list(map(str, command)), cwd=root, env=env, capture_output=True, timeout=360
        )
        if bool(result.returncode) != denied:
            detail = (result.stderr or result.stdout).decode("utf-8", errors="replace")[-2000:]
            raise RuntimeError(f"{command[2:4]} 명령 반환값 {result.returncode}: {detail}")
        return json.loads((result.stderr or result.stdout) if denied else result.stdout)

    probes = {}

    def managed(script, action, *, fresh=False, denied=False):
        flags = []
        if action != "rollback":
            path, pin = (
                (args.baseline, BASE_SHA) if script == base else (args.candidate, args.sha256)
            )
            flags = [
                "--scope",
                "user",
                "--client",
                "codex",
                "--profile",
                "mcp",
                "--source",
                path,
                "--sha256",
                pin,
                "--offline",
                "--wheelhouse",
                args.wheelhouse,
                "--lock-sha256",
                args.lock_sha256,
            ]
        if action == "install":
            flags.extend(["--data-dir", fresh_data if fresh else data])
        result = call(
            sys.executable,
            "-B",
            script / "install.py",
            action,
            "--prefix",
            fresh_prefix if fresh else prefix,
            "--client-home",
            fresh_home if fresh else home,
            "--project-dir",
            root,
            "--yes",
            "--json",
            *flags,
            denied=denied,
        )
        if action != "rollback":
            state = result["state"]
            require(
                state["offline"]
                and state["lock_sha256"] == args.lock_sha256
                and Path(state["wheelhouse"]).resolve() == args.wheelhouse
                and state["sha256"] == digest(script.parent / "dist" / state["wheel"]),
                "설치된 wheel 및 OS별 외부 의존성 잠금 불일치",
            )
        return result

    def installed(operation, mode):
        state = operation["state"]
        return call(
            operation["python"],
            "-IB",
            Path(__file__).resolve(),
            "_probe",
            mode,
            root,
            prefix,
            state["generation"],
            state["version"],
        )

    fresh = managed(rc, "install", fresh=True)
    probes["fresh"] = check_public(fresh["public_mcp_probe"])
    require(
        fresh["state"]["version"] == RC and not (fresh_data / "private.sqlite3").exists(),
        "신규 설치가 공개 전용 상태를 유지해야 함",
    )
    prior = managed(base, "install")
    probes["baseline"] = check_public(prior["public_mcp_probe"])
    require(prior["state"]["version"] == "0.4.0", "공개 이전판 버전")
    seed = installed(prior, "seed")
    original = contents(data / "private.sqlite3")
    public = snapshot(data)
    config = home / ".codex/config.toml"
    registered = config.read_bytes()
    tokens = [root / f"{name}.token" for name in ("owner", "reader", "writer")]
    watched = [data, data / "private.sqlite3", *tokens]
    acl, keys = permissions(watched), [digest(path) for path in tokens]
    active = managed(rc, "update")
    probes["upgrade"] = check_public(active["public_mcp_probe"])
    require(
        active["state"]["version"] == RC
        and active["state"]["previous_generation"] == prior["state"]["generation"],
        "업데이트 세대",
    )
    require(digest(data / "private.sqlite3") == public["private_file_sha256"], "자동 개인 DB 쓰기")

    def cli(*command):
        return call(active["python"], "-I", "-m", "chiron", "--data-dir", data, *command)

    backup = root / "backup"
    moved = cli("local-migrate", backup)
    require(cli("local-verify-backup", backup)["ok"], "백업 무결성")
    require(contents(backup / "private.sqlite3") == original, "백업의 기존 데이터 비교")
    version, rows = contents(data / "private.sqlite3")
    require(original[0] == 7 and version == moved["private_schema_version"] == 9, "DB 버전")
    require(
        len(original[1]) == 17 and all(rows.get(k) == v for k, v in original[1].items()),
        "17개 개인 테이블 정의 및 행 보존",
    )
    scopes = installed(active, "scopes")
    require(
        all(scopes[k] == seed[k] for k in ("application", "portfolio_sha256")), "합성 자료 보존"
    )
    require(
        permissions(watched) == acl and [digest(path) for path in tokens] == keys, "키 및 권한 보존"
    )
    current = snapshot(data)
    public_keys = ("id_url_sha256", "observations", "observation_versions")
    require(all(current[k] == public[k] for k in public_keys), "공개 공고 보존")
    error = managed(rc, "rollback", denied=True)
    require("schema" in error["message"].lower(), "스키마 비호환 시 롤백 거절")
    restored = root / "restored"
    cli("local-restore-backup", backup, restored)
    newer = root / "preserved-after-migration"
    data.rename(newer)
    shutil.copytree(newer, data, ignore=shutil.ignore_patterns("*.sqlite3*"))
    for name in ("public.sqlite3", "private.sqlite3"):
        shutil.copy2(restored / name, data / name)
    require(contents(data / "private.sqlite3") == original, "복원된 DB 테이블 및 행")
    rolled = managed(rc, "rollback")
    require(rolled["state"]["generation"] == prior["state"]["generation"], "이전 설치 세대 복귀")
    restored_probe = installed(rolled, "reopened")
    require(restored_probe == seed, "기존판으로 복원 데이터와 포트폴리오 재확인")
    post = call(
        rolled["python"], "-I", "-m", "chiron", "--data-dir", data, "doctor", "--json", "--probe"
    )
    probes["rollback"] = check_public(post["probe"])
    require(post["ok"] and config.read_bytes() == registered, "복원 후 공개 MCP 및 등록 설정")
    return {
        "status": "passed",
        "system": platform.system(),
        "release": platform.release(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "candidate": manifest,
        "baseline": base_manifest,
        "candidate_version": RC,
        "candidate_wheel_sha256": active["state"]["sha256"],
        "baseline_wheel_sha256": prior["state"]["sha256"],
        "mcp_wheelhouse_lock_sha256": args.lock_sha256,
        "installation_offline": True,
        "public_stdio": probes,
        "installed_product_origin_checks": 3,
        "old_schema": original[0],
        "new_schema": version,
        "unchanged_private_tables": 17,
        "pre_migration_backup_verified": True,
        "private_db_untouched_by_installer": True,
        "scope_checks": {
            key: scopes[key]
            for key in ("existing_permissions", "writer_before", "writer_after", "reader_after")
        },
        "permission_type": "DACL" if os.name == "nt" else "POSIX",
        "unchanged_permissions": len(watched),
        "unchanged_token_files": len(tokens),
        "fresh_private_db_absent": True,
        "public_history_preserved": True,
        "rollback_refused_after_migration": True,
        "restored_original_tables_and_rows": True,
        "rolled_back_version": rolled["state"]["version"],
        "registration_restored": True,
    }


if __name__ == "__main__":
    if len(sys.argv) == 7 and sys.argv[1] == "_probe":
        print(
            json.dumps(
                product_probe(
                    sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5], sys.argv[6]
                )
            )
        )
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        for option in ("baseline", "candidate", "wheelhouse", "output"):
            parser.add_argument("--" + option, type=Path, required=True)
        for option in ("sha256", "commit", "lock-sha256"):
            parser.add_argument("--" + option, required=True)
        args = parser.parse_args()
        for option in ("baseline", "candidate", "wheelhouse"):
            setattr(args, option, getattr(args, option).resolve(strict=True))
        with tempfile.TemporaryDirectory(prefix="chiron-rc2-") as temp:
            result = exercise(args, Path(temp).resolve())
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(json.dumps(result))
