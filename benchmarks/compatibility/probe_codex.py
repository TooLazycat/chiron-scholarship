"""Exercise the installed Codex client against the current CHIRON checkout without model turns."""

import argparse
import hashlib
import importlib.util
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import venv
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = "chiron-mcp"


class AppServer:
    def __init__(self, executable, project, env):
        self.proc = subprocess.Popen(
            [executable, "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=project,
            env=env,
            encoding="utf-8",
        )
        self.sequence = 0
        self.replies = queue.Queue()
        self.methods = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            try:
                self.replies.put(json.loads(line))
            except ValueError:
                continue
        self.replies.put(None)

    def write(self, message):
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def call(self, method, params):
        self.sequence += 1
        self.write({"id": self.sequence, "method": method, "params": params})
        deadline = time.monotonic() + 45
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"{method} did not complete in 45 seconds")
            try:
                reply = self.replies.get(timeout=remaining)
            except queue.Empty as error:
                raise TimeoutError(f"{method} did not complete in 45 seconds") from error
            if reply is None:
                raise RuntimeError(f"{method}: client exited with {self.proc.poll()}")
            if reply.get("id") != self.sequence or "method" in reply:
                continue
            if "error" in reply:
                error = reply["error"]
                raise RuntimeError(
                    f"{method}: {error.get('code')} {error.get('message', '')[:240]}"
                )
            self.methods.append(method)
            return reply["result"]

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc.stdout.close()


def _temporary_python(workdir):
    sdk = importlib.util.find_spec("mcp")
    if not sdk or not sdk.origin:
        raise RuntimeError("Run this benchmark with a Python that already has the optional MCP SDK")
    setup = workdir / "isolated venv"
    venv.EnvBuilder(with_pip=False).create(setup)
    python = setup / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    library = Path(
        subprocess.check_output(
            [python, "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"], text=True
        ).strip()
    )
    # Reuse the invoking SDK and the present checkout. The client launches a separate process.
    (library / "chiron-probe.pth").write_text(
        f"{ROOT / 'src'}\n{Path(sdk.origin).parent.parent}\n", encoding="utf-8"
    )
    return python


@contextmanager
def connection(executable, project, env, server):
    session = AppServer(executable, project, env)
    try:
        session.call(
            "initialize",
            {
                "clientInfo": {"name": "chiron-compatibility-probe", "version": "1"},
                "capabilities": {"experimentalApi": True},
            },
        )
        session.write({"method": "initialized"})
        thread = session.call(
            "thread/start",
            {
                "cwd": str(project),
                "ephemeral": True,
                "approvalPolicy": "never",
                "sandbox": "read-only",
            },
        )["thread"]["id"]
        status = session.call(
            "mcpServerStatus/list", {"serverName": server, "threadId": thread, "detail": "full"}
        )
        discovered = next(item for item in status["data"] if item["name"] == server)
        names = sorted(discovered["tools"])
        counts = {}

        def call(tool, **args):
            reply = session.call(
                "mcpServer/tool/call",
                {"threadId": thread, "server": server, "tool": tool, "arguments": args},
            )
            assert not reply.get("isError"), f"{tool} returned an MCP error"
            counts[tool] = counts.get(tool, 0) + 1
            content = reply.get("structuredContent")
            return json.loads(reply["content"][0]["text"]) if content is None else content

        yield (
            call,
            {
                "advertised_tools": names,
                "successful_calls": counts,
                "rpc_handshake_methods": session.methods[:3],
            },
        )
    finally:
        session.close()


# Digest of the 218 published snapshot identifiers and canonical URLs in the v0.2.0rc1 gate.
EXPECTED_DIGEST = "95d591a202f47514676c342a0904b262b93d08509ffd2d9f228a8010e58a22a8"


def public_flow(call, result):
    assert set(result["advertised_tools"]) == {
        "get_coverage",
        "get_opportunity",
        "get_opportunity_evidence",
        "get_opportunity_history",
        "get_source_status",
        "list_sources",
        "search_opportunities",
    }
    coverage = call("get_coverage")
    assert coverage["stored_unique_opportunities"] == 218
    records = []
    offset = 0
    for _ in range(12):
        page = call("search_opportunities", limit=20, offset=offset)
        records.extend(page["items"])
        next_offset = page["next_offset"]
        if next_offset is None:
            break
        assert next_offset > offset
        offset = next_offset
    assert len(records) == 218 and len({item["id"] for item in records}) == 218
    pairs = sorted((item["id"], item["canonical_url"]) for item in records)
    checksum = hashlib.sha256(
        "".join(f"{notice_id}\t{url}\n" for notice_id, url in pairs).encode()
    ).hexdigest()
    assert checksum == EXPECTED_DIGEST
    selected = next(
        item for item in records if item["evidence"]["title"].get("quote") and item["official_url"]
    )
    notice_id = selected["id"]
    args = {"opportunity_id": notice_id}
    notice = call("get_opportunity", **args)
    evidence = call("get_opportunity_evidence", **args)
    history = call("get_opportunity_history", **args)
    assert (
        notice == selected
        and evidence["evidence"] == selected["evidence"]
        and history["id"] == notice_id
        and history["versions"]
    )
    assert (
        evidence["evidence"]["title"]["quote"] == selected["title"]
        and evidence["evidence"]["title"]["url"] == selected["official_url"]
    )
    source = call("get_source_status", source_id=selected["source_ids"][0])
    sources = call("list_sources", limit=1)
    assert source["source"]["id"] == selected["source_ids"][0] and len(sources["sources"]) == 1
    blocked = next(
        source
        for source in coverage["sources"]
        if source.get("failure_code") == "ROBOTS_DISALLOWED"
    )
    failed = call("get_source_status", source_id=blocked["id"])
    empty_results = call("search_opportunities", source_id=blocked["id"], limit=1)
    scoped = next(
        source for source in empty_results["coverage"]["sources"] if source["id"] == blocked["id"]
    )
    assert failed["latest_status"] == scoped["status"] == "BLOCKED" and empty_results["items"] == []
    assert failed["recent_scans"][0]["failure_code"] == "ROBOTS_DISALLOWED"
    assert coverage["statuses"] == {"PARTIAL": 30, "DEGRADED": 5, "BLOCKED": 2, "UNVERIFIED": 157}
    filtered = call("search_opportunities", keyword="장학", limit=1)
    assert len(filtered["items"]) == 1 and "장학" in filtered["items"][0]["title"]
    result.update(
        public_ids=218,
        id_url_sha256=checksum,
        keyword="장학",
        keyword_result_sample_id=filtered["items"][0]["id"],
        evidence_sample={
            "id": notice_id,
            "source": selected["source_ids"][0],
            "official_url": selected["official_url"],
            "title_quote_matches": True,
            "history_versions": len(history["versions"]),
        },
        direct_https_universities=coverage["universities_with_direct_engine_details"],
        source_status_counts=coverage["statuses"],
        blocked_sample={
            "source_id": blocked["id"],
            "status": scoped["status"],
            "failure_code": failed["recent_scans"][0]["failure_code"],
            "search_items": 0,
        },
    )
    return notice_id


def private_flow(call, result, notice_id):
    # The fixture declares confirmation for this synthetic experience only.
    initial = call("get_profile")
    assert initial["profile"] == {"version": 0} and initial["experiences"] == []
    profile = {
        "enrollment": "enrolled",
        "year": 2,
        "major": "합성 검증 전공",
        "preferred_categories": ["general"],
        "interests": ["장학"],
    }
    saved = call("update_profile", profile=profile, expected_version=0)
    assert saved["version"] == 1
    fixture = {
        "title": "합성 검증 경험",
        "action": "평가용 행을 대조했습니다.",
        "status": "user_confirmed",
        "evidence_ref": "fixture:chiron-client-local",
    }
    experience = call("save_experience", experience=fixture)
    exp_id = experience["id"]
    saved_read = call("get_profile")
    assert saved_read["profile"] == profile | {"version": 1} and saved_read["experiences"] == [
        experience
    ]
    recommendations = call("recommend_opportunities", limit=2)
    assert recommendations["opportunities_considered"] == 218 and recommendations["items"]
    assert all(
        item["opportunity"]["official_url"] and "eligibility" in item
        for item in recommendations["items"]
    )
    draft = call(
        "prepare_application",
        opportunity_id=notice_id,
        question={
            "prompt": "확인한 경험에서 본인의 역할을 적어 주세요.",
            "limit": 300,
            "unit": "characters",
        },
        experience_ids=[exp_id],
    )
    assert draft["review_status"] == "pending" and draft["state"] == "ready_for_review"
    assert len(draft["claims"]) == 1 and draft["claims"][0]["experience_id"] == exp_id
    assert (
        draft["claims"][0]["evidence_ref"] == fixture["evidence_ref"]
        and draft["claims"][0]["value"] == fixture["action"]
        and draft["text"] == draft["claims"][0]["sentence"]
    )
    application = call("get_application_status", opportunity_id=notice_id)["application"]
    assert application["status"] == "drafting" and application["drafts"][0]["id"] == draft["id"]
    result.update(
        synthetic_fixture=True,
        profile_version=1,
        confirmed_experiences=1,
        scope_considered=218,
        recommended_returned=len(recommendations["items"]),
        draft_claims_equal_evidence=1,
        review=draft["review_status"],
        application_stage=application["status"],
    )
    return saved_read, draft["id"]


def collect(server_python=None, *, scenario_data=None):
    executable = shutil.which("codex")
    if executable is None:
        raise RuntimeError("Codex CLI is unavailable")
    with tempfile.TemporaryDirectory(prefix="chiron-client-proof-") as tmp:
        base = Path(tmp)
        home = base / "profile"
        project = base / "workspace"
        project.mkdir()
        ambient = base / "ambient python modules"
        for directory in (project, ambient):
            placeholder = directory / "chiron"
            placeholder.mkdir(parents=True)
            (placeholder / "__init__.py").touch()
        config_home = home / ".codex"
        config_home.mkdir(parents=True)
        # The release scenario supplies its own freshly created, temporary installation DB.
        data = Path(scenario_data) if scenario_data is not None else base / "public data"
        python = Path(server_python).absolute() if server_python else _temporary_python(base)
        # Offline endpoint and file-only authentication keep this probe independent of a provider account.
        config = config_home / "config.toml"
        config.write_text(
            """cli_auth_credentials_store = "file"
check_for_update_on_startup = false
model_provider = "chiron-offline"
model = "chiron-offline"
[model_providers.chiron-offline]
name = "CHIRON offline test"
base_url = "http://127.0.0.1:1/v1"
wire_api = "responses"
requires_openai_auth = false
[analytics]
enabled = false
""",
            encoding="utf-8",
        )
        env = {
            k: os.environ[k]
            for k in ("PATH", "TMPDIR", "SYSTEMROOT", "WINDIR", "LANG")
            if k in os.environ
        }
        env.update(
            HOME=str(home),
            USERPROFILE=str(home),
            CODEX_HOME=str(config_home),
            PYTHONPATH=str(ambient),
        )

        def run(argv):
            process = subprocess.run(
                argv, capture_output=True, text=True, cwd=project, env=env, timeout=40
            )
            if process.returncode:
                raise RuntimeError(
                    f"Local subprocess returned {process.returncode} for {Path(argv[0]).name} {argv[1]}"
                )
            return process.stdout

        def lifecycle(action):
            return json.loads(
                run(
                    [
                        python,
                        "-I",
                        "-m",
                        "chiron.client_config",
                        action,
                        "codex",
                        "--scope",
                        "user",
                        "--python",
                        python,
                        "--project-dir",
                        project,
                        "--home",
                        home,
                        "--data-dir",
                        data,
                    ]
                )
            )

        plan = lifecycle("plan")
        assert plan["entry"]["args"][:3] == ["-I", "-m", "chiron"]
        cli = run([executable, "--version"]).strip()
        runtime = run([python, "-I", "-m", "chiron", "--version"]).strip()
        sdk_version = run(
            [python, "-I", "-c", "from importlib.metadata import version; print(version('mcp'))"]
        ).strip()
        seed = json.loads(
            run([python, "-I", "-m", "chiron", "--data-dir", str(data), "init-sample"])
        )
        assert seed["sample_matches"]
        run(plan["native_add_argv"])
        reg = json.loads(run([executable, "mcp", "get", NAME, "--json"]))
        assert reg["enabled"] and reg["name"] == NAME and reg["transport"]["type"] == "stdio"
        assert (
            reg["transport"]["command"] == str(python)
            and reg["transport"]["args"] == plan["entry"]["args"]
        )
        run(plan["native_remove_argv"])
        assert not json.loads(run([executable, "mcp", "list", "--json"]))
        baseline = config.read_bytes()
        managed = [lifecycle(a)["status"] for a in ("register", "register")]
        assert (
            json.loads(run([executable, "mcp", "get", NAME, "--json"]))["transport"]["args"]
            == plan["entry"]["args"]
        )
        with connection(executable, project, env, NAME) as (call, public):
            notice_id = public_flow(call, public)
        managed.extend(lifecycle(a)["status"] for a in ("unregister", "restore", "unregister"))
        assert config.read_bytes() == baseline
        token_file = home / "synthetic-token"
        account = json.loads(
            run(
                [
                    python,
                    "-I",
                    "-m",
                    "chiron",
                    "--data-dir",
                    str(data),
                    "account-new",
                    "--token-file",
                    token_file,
                ]
            )
        )
        assert "token" not in account
        secret = token_file.read_text(encoding="ascii").strip()
        assert len(secret) == 43
        private_name = "chiron-private-probe"
        run(
            [
                executable,
                "mcp",
                "add",
                "--env",
                f"CHIRON_TOKEN_FILE={token_file}",
                private_name,
                "--",
                str(python),
                *plan["entry"]["args"],
                "--personal",
            ]
        )
        assert secret.encode() not in config.read_bytes()
        with connection(executable, project, env, private_name) as (call, personal):
            assert len(personal["advertised_tools"]) == 13
            saved, draft_id = private_flow(call, personal, notice_id)
        with connection(executable, project, env, private_name) as (call, restart):
            assert call("get_profile") == saved
            application = call("get_application_status", opportunity_id=notice_id)["application"]
            assert (
                application["drafts"][0]["id"] == draft_id and application["status"] == "drafting"
            )
            restart.update(
                separate_app_server_process=True,
                profile_mirror=True,
                experience_mirror=True,
                draft_mirror=True,
            )
        run([executable, "mcp", "remove", private_name])
        assert not json.loads(run([executable, "mcp", "list", "--json"]))
        result = {
            "schema_version": 2,
            "checked_at": datetime.now(UTC).isoformat(),
            "chiron_version": runtime,
            "mcp_sdk": sdk_version,
            "os": sys.platform,
            "native_client": cli,
            "server_runtime": "provided installed Python"
            if server_python
            else "checkout injected into a temporary venv with previously installed SDK",
            "profile": "temporary Codex user home, file-only auth, no copied login, loopback-only model provider",
            "native_registration_commands": ["add", "get --json", "remove", "list --json"],
            "client_managed_lifecycle": managed,
            "native_transport": "stdio",
            "sample_origin": "fresh temporary installer database"
            if scenario_data is not None
            else "fresh temporary native-probe database",
            "python_isolated_launch": {
                "flag": "-I",
                "workspace_has_empty_same_named_package": True,
                "ambient_pythonpath_has_empty_same_named_package": True,
            },
            "public": public,
            "explicit_private": personal,
            "private_restart": restart,
            "managed_config_restored_byte_for_byte": True,
            "model_turns_requested": 0,
            "provider_api_keys_supplied": 0,
            "scope": "Native client RPC chosen by a deterministic probe. Tool selection by a model and graphical account workflow were not exercised.",
            "other_clients": {
                client: {
                    "cli_found_on_path": shutil.which(client) is not None,
                    "native_e2e": "not_run",
                    "config_validation": "isolated fixture tests",
                }
                for client in ("claude", "gemini")
            },
            "scenario_evidence": {
                "S03": "native_registration_commands",
                "S04": "separate public and private stdio server processes",
                "S05": "public.rpc_handshake_methods",
                "S06": "public.advertised_tools and successful_calls",
                "S07": "public.keyword and keyword_result_sample_id",
                "S08": "public.evidence_sample",
                "S09": "public.blocked_sample and source_status_counts",
                "S10": "explicit_private.profile_version and confirmed_experiences",
                "S11": "explicit_private.scope_considered and recommended_returned",
                "S12": "explicit_private.draft_claims_equal_evidence and review",
                "S13": "private_restart",
            },
            "installer_scenarios_measured_separately": ["S01", "S02", "S14", "S15", "S16"],
        }
        assert secret not in json.dumps(result, ensure_ascii=False)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--server-python",
        type=Path,
        help="Use a full installed candidate interpreter instead of the current checkout",
    )
    args = parser.parse_args()
    rendered = json.dumps(collect(args.server_python), indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
