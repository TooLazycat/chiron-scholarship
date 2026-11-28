"""Measure the real offline installer and native Codex together in an isolated, disposable profile."""

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PUBLIC_IDENTITY = (218, "95d591a202f47514676c342a0904b262b93d08509ffd2d9f228a8010e58a22a8")
OTHER = "retained-fixture"
NAME = "chiron-mcp"
CONFIG = b"""# Pre-existing settings for the disposable compatibility profile
cli_auth_credentials_store = "file"
check_for_update_on_startup = false
model_provider = "local-probe"
model = "local-probe"
[model_providers.local-probe]
name = "Offline release probe"
base_url = "http://127.0.0.1:1/v1"
wire_api = "responses"
requires_openai_auth = false
[analytics]
enabled = false
[mcp_servers.retained-fixture]
enabled = false
command = "retained-fixture-placeholder"
args = ["--version"]
"""


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def locked_versions(kit):
    versions = {}
    for line in (kit / "requirements.lock").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, value = line.split()[0].split("==", 1)
            if name in versions:
                raise ValueError("Duplicate locked distribution")
            versions[name] = value
    return versions


def source_hash(path):
    return file_digest(path / "RELEASE-MANIFEST.json" if path.is_dir() else path)


def public_identity(directory):
    uri = (directory / "public.sqlite3").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        pairs = db.execute("SELECT id, canonical_url FROM opportunities ORDER BY id").fetchall()
    identity = len(pairs), digest("".join(f"{ident}\t{url}\n" for ident, url in pairs).encode())
    if identity != PUBLIC_IDENTITY:
        raise ValueError(
            "Installed public opportunity identifiers or URLs differ from the baseline"
        )
    return identity


def preserved_profile(directory, account):
    uri = (directory / "private.sqlite3").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        row = db.execute(
            "SELECT version, fields FROM profiles WHERE user_id=? ORDER BY version DESC LIMIT 1",
            (account,),
        ).fetchone()
    assert row is not None
    return json.loads(row[1]) | {"version": row[0]}


def generations(prefix):
    return sorted(f.name for f in (prefix / "generations").iterdir() if f.is_dir())


def load_probe():
    spec = importlib.util.spec_from_file_location(
        "chiron_release_native_probe", HERE / "probe_codex.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--initial-source", type=Path, required=True, help="Earlier real wheel or release"
    )
    parser.add_argument(
        "--updated-source",
        type=Path,
        required=True,
        help="Different final wheel or release under test",
    )
    parser.add_argument("--initial-sha256", required=True)
    parser.add_argument("--updated-sha256", required=True)
    parser.add_argument(
        "--expect-versions",
        nargs=2,
        metavar=("INITIAL", "UPDATED"),
        help="Require exact installed versions for a cross-version upgrade (default: two distinct builds of the same version)",
    )
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("--lock-sha256", required=True)
    parser.add_argument(
        "--updated-wheelhouse",
        type=Path,
        help="Reviewed target kit for a dependency-changing upgrade",
    )
    parser.add_argument("--updated-lock-sha256", help="SHA-256 of the target kit lock")
    parser.add_argument(
        "--bundled-update-kit",
        action="store_true",
        help="Require the updated release archive/directory to supply the reviewed target kit",
    )
    parser.add_argument("--installer", type=Path, default=ROOT / "scripts/install.py")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    assert __debug__, "Run this verifier without Python optimization"
    codex = shutil.which("codex")
    if codex is None:
        parser.error("This native-client scenario requires an installed Codex CLI")
    for key in ("initial_source", "updated_source", "wheelhouse", "installer"):
        setattr(args, key, getattr(args, key).resolve(strict=True))
    identical = args.initial_sha256 == args.updated_sha256
    if (
        identical
        or source_hash(args.initial_source) != args.initial_sha256
        or source_hash(args.updated_source) != args.updated_sha256
    ):
        parser.error("Supply two distinct, verified input artifact SHA-256 digests")
    if file_digest(args.wheelhouse / "requirements.lock") != args.lock_sha256:
        parser.error("The offline kit differs from the supplied lock digest")
    if bool(args.updated_wheelhouse) != bool(args.updated_lock_sha256):
        parser.error("Supply the updated wheelhouse and its trusted lock digest together")
    updated_kit = (args.updated_wheelhouse or args.wheelhouse).resolve(strict=True)
    updated_lock = args.updated_lock_sha256 or args.lock_sha256
    if file_digest(updated_kit / "requirements.lock") != updated_lock:
        parser.error("The updated kit differs from the supplied lock digest")
    initial_pins = locked_versions(args.wheelhouse)
    updated_pins = locked_versions(updated_kit)
    if args.bundled_update_kit and not (
        args.updated_source.is_dir() or args.updated_source.suffix == ".zip"
    ):
        parser.error("An embedded update kit requires a release ZIP or extracted release folder")
    timings = {}
    began = perf_counter()

    def measure(label, callback):
        start = perf_counter()
        out = callback()
        timings[label] = round(perf_counter() - start, 3)
        return out

    probe = load_probe()
    with tempfile.TemporaryDirectory(prefix="chiron-release-gate-") as temp:
        root = Path(temp).resolve()
        home = root / "isolated home"
        project = root / "project with spaces"
        prefix = root / "managed runtime"
        data = root / "shared data"
        project.mkdir()
        config_home = home / ".codex"
        config_home.mkdir(parents=True)
        config = config_home / "config.toml"
        config.write_bytes(CONFIG)
        env = {
            k: os.environ[k]
            for k in (
                "PATH",
                "TMPDIR",
                "SYSTEMROOT",
                "WINDIR",
                "LANG",
                "LC_ALL",
                "PATHEXT",
                "COMSPEC",
            )
            if k in os.environ
        }
        env.update(
            HOME=str(home),
            USERPROFILE=str(home),
            CODEX_HOME=str(config_home),
            PIP_NO_INDEX="1",
            PIP_DISABLE_PIP_VERSION_CHECK="1",
            PIP_CONFIG_FILE=os.devnull,
            PYTHONDONTWRITEBYTECODE="1",
        )
        # Use one immutable manager implementation across every subprocess in this measurement.
        manager_root = args.installer.parents[1]
        manager_copy = root / "installer source"
        manager_hashes = {}
        for filename in (
            "scripts/install.py",
            "scripts/install_source.py",
            "scripts/install_data.py",
            "configs/distribution-constraints.txt",
        ):
            origin = args.installer if filename == "scripts/install.py" else manager_root / filename
            dest = manager_copy / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(origin.read_bytes())
            manager_hashes[filename] = file_digest(dest)

        def run(argv, *, extra=None):
            proc = subprocess.run(
                argv,
                cwd=project,
                env=env | (extra or {}),
                capture_output=True,
                encoding="utf-8",
                timeout=240,
            )
            if proc.returncode:
                # Installer failures use a structured error; private command output never appears in the report.
                try:
                    diagnostic = json.loads(proc.stdout or proc.stderr)
                    detail = diagnostic.get("error") or diagnostic.get("reason") or "failed"
                except (ValueError, AttributeError):
                    detail = "failed"
                raise RuntimeError(
                    f"{Path(argv[0]).name} {Path(str(argv[1])).name} {argv[2] if len(argv) > 2 else ''}: {detail} (exit {proc.returncode})"
                )
            return proc.stdout

        def manager(action, source=None, sha=None):
            cmd = [
                sys.executable,
                manager_copy / "scripts/install.py",
                action,
                "--prefix",
                prefix,
                "--data-dir",
                data,
                "--client-home",
                home,
                "--project-dir",
                project,
                "--scope",
                "user",
                "--yes",
                "--json",
            ]
            if source is not None:
                cmd.extend(
                    [
                        "--source",
                        source,
                        "--sha256",
                        sha,
                        "--profile",
                        "mcp",
                        "--offline",
                        "--client",
                        "codex",
                    ]
                )
                if action != "update":
                    cmd.extend(["--wheelhouse", args.wheelhouse, "--lock-sha256", args.lock_sha256])
                elif not args.bundled_update_kit:
                    cmd.extend(["--wheelhouse", updated_kit, "--lock-sha256", updated_lock])
            return json.loads(run(cmd))

        def native_entries():
            return {
                item["name"]: item for item in json.loads(run([codex, "mcp", "list", "--json"]))
            }

        def entry_check(stable, isolated=False):
            entries = native_entries()
            assert set(entries) == {NAME, OTHER}
            other = entries[OTHER]
            assert (
                not other["enabled"]
                and other["transport"]["command"] == "retained-fixture-placeholder"
            )
            registration = entries[NAME]["transport"]
            assert (
                registration["type"] == "stdio"
                and registration["command"] == str(stable)
                and registration["args"][-3:] == [str(data), "mcp", "--collection"]
            )
            if isolated:
                assert registration["args"][:3] == ["-I", "-m", "chiron"]
            return registration

        assert not prefix.exists() and not data.exists() and set(native_entries()) == {OTHER}
        first = measure(
            "S01_first_offline_install",
            lambda: manager("install", args.initial_source, args.initial_sha256),
        )
        first_state = first["state"]
        stable = Path(first["python"])
        assert stable.is_file() and first_state["offline"] and first_state["profile"] == "mcp"
        initial_generation = first_state["generation"]
        assert generations(prefix) == [initial_generation]
        assert len(first_state["clients"]) == 1
        entry_check(stable)
        identity = public_identity(data)

        def engine(*command, token=None):
            return json.loads(
                run(
                    [stable, "-I", "-m", "chiron", "--data-dir", data, *command],
                    extra={"CHIRON_TOKEN_FILE": str(token)} if token else None,
                )
            )

        deps_script = """import json, sys
import anyio, chiron, mcp, pydantic, pypdf
from importlib.metadata import version
print(json.dumps({p:version(p) for p in ['project-chiron', *sys.argv[1:]]}))
"""
        before_deps = measure(
            "S02_initial_imports",
            lambda: json.loads(run([stable, "-I", "-c", deps_script, *initial_pins])),
        )
        assert before_deps == initial_pins | {"project-chiron": first_state["version"]}
        token_file = home / "fixture-account"
        account = engine("account-new", "--token-file", token_file)
        assert token_file.is_file() and "token" not in account
        profile = {"major": "합성 설치 시험 전공", "interests": ["공공 데이터"], "year": 2}
        profile_doc = root / "profile.json"
        profile_doc.write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")
        saved = engine("put-profile", profile_doc, token=token_file)
        assert saved == profile | {"version": 1}
        assert engine("profile", token=token_file)["profile"] == saved
        original_registration = config.read_bytes()
        same = measure(
            "S14_same_wheel_reinstall",
            lambda: manager("install", args.initial_source, args.initial_sha256),
        )
        assert same["state"]["generation"] == initial_generation and generations(prefix) == [
            initial_generation
        ]
        assert len(same["state"]["clients"]) == 1 and config.read_bytes() == original_registration
        entry_check(stable)
        assert (
            public_identity(data) == identity
            and engine("profile", token=token_file)["profile"] == saved
        )
        updated = measure(
            "S15_distinct_wheel_update",
            lambda: manager("update", args.updated_source, args.updated_sha256),
        )
        state = updated["state"]
        assert (
            first_state["lock_sha256"] == args.lock_sha256 and state["lock_sha256"] == updated_lock
        )
        if args.bundled_update_kit:
            assert Path(state["wheelhouse"]) == prefix / "wheelhouses" / updated_lock
        versions = (first_state["version"], state["version"])
        if args.expect_versions:
            assert versions == tuple(args.expect_versions)
        else:
            assert versions[0] == versions[1]
        assert (
            state["sha256"] != first_state["sha256"] and state["generation"] != initial_generation
        )
        assert (
            Path(updated["python"]) == stable
            and len(state["clients"]) == 1
            and set(generations(prefix)) == {initial_generation, state["generation"]}
        )
        registration = entry_check(stable, isolated=True)
        assert (
            public_identity(data) == identity
            and engine("profile", token=token_file)["profile"] == saved
        )
        deps = measure(
            "S02_updated_imports",
            lambda: json.loads(run([stable, "-I", "-c", deps_script, *updated_pins])),
        )
        assert deps == updated_pins | {"project-chiron": versions[1]}

        def check_manager_server():
            with probe.connection(codex, project, env, NAME) as (call, observed):
                probe.public_flow(call, observed)
                return observed

        installed_server = measure("S03_to_S09_manager_registered_native_rpc", check_manager_server)
        # The full native probe uses the same installed interpreter and DB with another disposable Codex profile.
        full = measure(
            "S03_to_S13_installed_native_public_private",
            lambda: probe.collect(stable, scenario_data=data),
        )
        assert (
            full["public"]["id_url_sha256"] == identity[1]
            and full["private_restart"]["draft_mirror"]
        )
        latency = measure(
            "installed_stdio_latency",
            lambda: json.loads(
                run(
                    [
                        stable,
                        "-I",
                        HERE / "latency.py",
                        "--server-python",
                        stable,
                        "--data-dir",
                        data,
                    ]
                )
            ),
        )
        assert (
            latency["process_spawn_through_initialize"]["n"] == 5
            and latency["korean_search_three_results"]["n"] == 25
        )
        assert (
            public_identity(data) == identity
            and engine("profile", token=token_file)["profile"] == saved
        )
        removed = measure("S16_uninstall", lambda: manager("uninstall"))
        assert (
            removed["status"] == "uninstalled"
            and removed["data_preserved"]
            and not (prefix / "current.json").exists()
            and not stable.exists()
        )
        assert config.read_bytes() == CONFIG and set(native_entries()) == {OTHER}
        assert (
            public_identity(data) == identity
            and preserved_profile(data, account["account_id"]) == saved
            and token_file.exists()
        )
        sidecars = {"client-registration.json": full, "latency.json": latency}
        outputs = {
            name: json.dumps(content, indent=2, ensure_ascii=False) + "\n"
            for name, content in sidecars.items()
        }
        result = {
            "schema_version": 1,
            "checked_at": datetime.now(UTC).isoformat(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "installer_python": platform.python_version(),
            "installer_component_sha256": manager_hashes,
            "native_client": full["native_client"],
            "starting_environment": "new temporary home/prefix/project/data, with a disabled unrelated Codex registration",
            "sources": {
                "initial": {
                    "kind": "directory"
                    if args.initial_source.is_dir()
                    else args.initial_source.suffix,
                    "artifact_sha256": args.initial_sha256,
                    "wheel_sha256": first_state["sha256"],
                    "version": first_state["version"],
                },
                "updated": {
                    "kind": "directory"
                    if args.updated_source.is_dir()
                    else args.updated_source.suffix,
                    "artifact_sha256": args.updated_sha256,
                    "wheel_sha256": state["sha256"],
                    "version": state["version"],
                },
            },
            "kit": {
                "profile": "mcp",
                "offline": True,
                "lock_sha256": updated_lock,
                "initial_lock_sha256": args.lock_sha256,
                "initial_distribution_versions": before_deps,
                "updated_kit_origin": "embedded release kit"
                if args.bundled_update_kit
                else "explicit pinned wheelhouse",
                "wheels_in_kit": len(list(updated_kit.glob("*.whl"))),
                "installed_distribution_versions": deps,
            },
            "scenarios": {
                "S01": {"new_install": True, "generations": 1, "client_entries": 1},
                "S02": {
                    "imports_after_install_and_update": True,
                    "protocol_tool_calls_verified": True,
                },
                "S03-S09": {
                    "registration": "user-scoped server installed by the manager and loaded from the disposable project",
                    "native_manager_entry_tools": len(installed_server["advertised_tools"]),
                    "successful_calls": installed_server["successful_calls"],
                    "search_scope": installed_server["public_ids"],
                    "blocked_sample": installed_server["blocked_sample"],
                },
                "S10-S13": {
                    "same_installed_interpreter": True,
                    "same_temporary_database": True,
                    "separate_private_test_registration": True,
                    "draft_persisted_across_client_restart": True,
                },
                "S14": {
                    "identical_generation": True,
                    "generations": 1,
                    "registered_chiron_names": 1,
                    "config_byte_identical": True,
                    "synthetic_profile_unchanged": True,
                },
                "S15": {
                    "distinct_release_builds_same_version": versions[0] == versions[1],
                    "upgraded_across_versions": versions[0] != versions[1],
                    "stable_interpreter_path": True,
                    "active_generation_changed": True,
                    "retained_generations": 2,
                    "client_entries": len(state["clients"]),
                    "isolated_launch": registration["args"][0] == "-I",
                    "id_url_sha256_after_update": identity[1],
                    "preserved_profile_version": saved["version"],
                },
                "S16": {
                    "unrelated_config_byte_identical": True,
                    "unrelated_native_server_count": 1,
                    "active_runtime_removed": True,
                    "public_records_after_removal": identity[0],
                    "public_id_url_sha256_after_removal": identity[1],
                    "synthetic_private_profile_version": saved["version"],
                    "credential_file_preserved": True,
                },
            },
            "scenario_ids_verified": [f"S{i:02d}" for i in range(1, 17)],
            "model_turns_requested": 0,
            "paid_api_calls": 0,
            "client_tool_selection": "explicit app-server calls in an ephemeral thread",
            "sidecar_sha256": {name: digest(text.encode()) for name, text in outputs.items()},
            "elapsed_seconds_by_stage": timings,
            "elapsed_total_seconds": round(perf_counter() - began, 3),
        }
        outputs["installed-lifecycle.json"] = (
            json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        )
        secret = token_file.read_text(encoding="ascii").strip()
        assert all(
            secret not in text and str(root) not in text and str(Path.home()) not in text
            for text in outputs.values()
        )
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, content in outputs.items():
            with tempfile.NamedTemporaryFile(dir=args.output_dir, delete=False) as stream:
                stage = Path(stream.name)
                stream.write(content.encode("utf-8"))
            try:
                os.replace(stage, args.output_dir / name)
            finally:
                stage.unlink(missing_ok=True)
        print(
            json.dumps(
                {
                    "scenarios": 16,
                    "seconds": result["elapsed_total_seconds"],
                    "sidecar_sha256": result["sidecar_sha256"],
                    "lifecycle_sha256": digest(outputs["installed-lifecycle.json"].encode()),
                }
            )
        )


if __name__ == "__main__":
    main()
