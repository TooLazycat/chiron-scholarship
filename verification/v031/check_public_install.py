"""Check a verified public ZIP with an isolated installed Codex configuration on a Mac."""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "benchmarks/compatibility"))
import probe_codex  # noqa: E402
from client_wire_receipt import environment  # noqa: E402
from verify_release import verify  # noqa: E402


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def inspect_archive(path, sha, product, version):
    receipt = verify(path, expected_sha256=sha)
    require(receipt.get("distribution") == "public-synthetic", "Expected the public bundle")
    require(receipt["git_commit"] == product, "ZIP differs from the frozen product")
    with zipfile.ZipFile(path) as archive:
        manifest = tomllib.loads(archive.read("project-chiron/pyproject.toml").decode())
    require(manifest["project"]["version"] == version, "Package version mismatch")
    return receipt


def validate_install(args):
    path = args.archive.resolve()
    receipt = inspect_archive(path, args.sha256, args.commit, args.version)
    codex = shutil.which("codex")
    require(codex, "Codex CLI is required for the native RPC check")
    with tempfile.TemporaryDirectory(prefix="chiron-public-install-") as folder:
        root = Path(folder).resolve()
        home, work, prefix, data = (
            root / part for part in ("합성 사용자", "project", "runtime", "data")
        )
        private_config = home / ".codex"
        private_config.mkdir(parents=True)
        work.mkdir()
        config = private_config / "config.toml"
        # Account-free local provider. The app-server test never sends turn/start.
        prior = (
            'cli_auth_credentials_store = "file"\ncheck_for_update_on_startup = false\n'
            'model_provider = "local-check"\nmodel = "unused"\n[model_providers.local-check]\n'
            'name = "Offline check"\nbase_url = "http://127.0.0.1:1/v1"\n'
            'wire_api = "responses"\nrequires_openai_auth = false\n[analytics]\nenabled = false\n'
        )
        config.write_text(prior, encoding="utf-8")
        env = environment(home) | {
            "CODEX_HOME": str(private_config),
            "XDG_CACHE_HOME": str(home / "cache"),
            "TMPDIR": str(root),
            "PIP_CONFIG_FILE": os.devnull,
            "PIP_NO_INDEX": "1",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        }

        def run(command):
            process = subprocess.run(
                list(map(str, command)),
                cwd=work,
                env=env,
                capture_output=True,
                text=True,
                timeout=240,
            )
            if process.returncode:
                raise RuntimeError((process.stderr or process.stdout)[-1000:])
            return json.loads(process.stdout)

        with zipfile.ZipFile(path) as archive:
            archive.extractall(work)
        installed_scripts = work / "project-chiron" / "scripts"
        installer = [sys.executable, "-EBs", installed_scripts / "install.py"]
        skill = [sys.executable, "-EBs", installed_scripts / "install_skill.py"]
        config_args = ["--client-home", home, "--project-dir", work]
        runtime_args = ["--prefix", prefix, *config_args]
        register = ["--client", "codex", "--scope", "user"]
        install = [
            *installer,
            "install",
            *runtime_args,
            *register,
            "--data-dir",
            data,
            "--source",
            path,
            "--sha256",
            args.sha256,
            "--offline",
        ]
        run([*install, "--dry-run"])
        require(not prefix.exists() and not data.exists(), "Preview changed destination")
        started = time.monotonic()
        installed = run([*install, "--yes"])
        duration = round(time.monotonic() - started, 3)
        require(installed["state"]["version"] == args.version, "Installed version mismatch")
        probe = installed["public_mcp_probe"]
        require(probe["ok"] and probe["server_version"] == args.version, "Installed MCP failed")
        registration = tomllib.loads(config.read_text())
        require(registration["model_provider"] == "local-check", "Existing setting lost")
        require(set(registration["mcp_servers"]) == {"chiron-mcp"}, "Unexpected MCP configuration")
        config_hash = config.read_bytes()
        run([*skill, "install", *config_args, *register, "--yes"])
        skills = run([*skill, "status", *config_args, *register])["skills"]
        require(
            {entry["name"] for entry in skills} == {"chiron-install", "chiron-opportunities"}
            and all(
                entry["current_source"] and Path(entry["path"]).is_relative_to(home)
                for entry in skills
            ),
            "Skills differ from the contents of the public bundle",
        )
        repeated = run([*install, "--yes"])
        require(repeated["public_mcp_probe"]["ok"], "Idempotent install probe failed")
        require(config_hash == config.read_bytes(), "Reinstall modified the client configuration")
        sessions = []
        for _ in range(2):
            with probe_codex.connection(codex, work, env, "chiron-mcp") as (call, observation):
                require(
                    set(observation["advertised_tools"]) == set(probe["called_tools"]),
                    "Native client did not discover all installed public tools",
                )
                coverage = call("get_coverage")
                result = call(
                    "search_opportunities", keyword="장학", source_id="fixture:install", limit=1
                )
                require(
                    coverage["stored_unique_opportunities"] == 1,
                    "Fresh public DB is not synthetic-only",
                )
                require(len(result["items"]) == 1, "Korean fixture search failed")
                hit = result["items"][0]
                detail = call("get_opportunity", opportunity_id=hit["id"])
                evidence = call("get_opportunity_evidence", opportunity_id=hit["id"])
                title = evidence["evidence"]["title"]
                require(
                    detail["id"] == hit["id"] == evidence["id"]
                    and "합성" in detail["title"]
                    and not detail["official_url"]
                    and detail["canonical_url"] == title["url"]
                    and title["status"] == "UNVERIFIED",
                    "Fixture identity or source evidence did not match",
                )
                sessions.append(
                    {
                        "id": hit["id"],
                        "fixture_url": title["url"],
                        "calls": observation["successful_calls"],
                    }
                )
        require(sessions[0] == sessions[1], "Native result changed after app-server restart")
        require(not (data / "private.sqlite3").exists(), "Public mode created a private database")
        check = run([*installer, "doctor", *runtime_args])
        require(check["ok"], "Doctor did not pass")
        return {
            "schema": "chiron.public-install/1",
            "observed_at": datetime.now(UTC).isoformat(),
            "product_commit": args.commit,
            "version": args.version,
            "archive_sha256": receipt["zip_sha256"],
            "archive_members_checked": receipt["verified_files"],
            "platform": f"{platform.system()} {platform.mac_ver()[0]} {platform.machine()}",
            "python": platform.python_version(),
            "codex_version": subprocess.check_output(
                [codex, "--version"], env=env, cwd=work, text=True
            ).strip(),
            "first_install_seconds": duration,
            "existing_user_paths_accessed_for_configuration": False,
            "registered_skills": sorted(entry["name"] for entry in skills),
            "reinstall_preserved_client_configuration": True,
            "installed_stdio_sessions": probe["initialized_sessions"],
            "native_public_tool_names": observation["advertised_tools"],
            "native_restarts_checked": 1,
            "native_sessions": sessions,
            "public_seed": {"count": 1, "type": "synthetic", "live_checked": False},
            "native_model_turns": 0,
            "external_model_api_calls": 0,
            "private_db_created": False,
            "doctor": "PASSED",
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = validate_install(args)
    with args.output.open("x", encoding="utf-8") as file:
        file.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
