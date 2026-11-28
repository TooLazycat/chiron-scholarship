"""Run real on-device client sessions. Default never starts a model turn."""

import argparse
import getpass
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "benchmarks/compatibility"))
sys.path.insert(0, str(ROOT / "scripts"))

import probe_codex  # noqa: E402
import verify_device  # noqa: E402
from client_wire_receipt import environment  # noqa: E402

from chiron import __version__  # noqa: E402
from chiron.integrations.mcp_server import PUBLIC_TOOLS  # noqa: E402
from chiron.sample import initialize  # noqa: E402

CLIENTS = ("codex", "claude", "gemini")
DEVICES = {
    "macbook-m1": "mac",
    "windows-desktop": "desktop",
    "windows-laptop": "laptop",
    "msi-ubuntu-vm": "ubuntu-vm",
}
PANEL = "benchmarks/hardening_022/panel.json"
IDENTITY = "benchmarks/compatibility/public_identity_218.json"
SERVER = "chiron-mcp"
PROMPT = (
    "저장된 공개 표본에서 '장학'으로 검색해서 제목에 장학이 들어간 공고 하나를 찾아줘. "
    "상세 내용과 원문 근거를 확인한 뒤 공고 ID와 공식 원문 URL을 그대로 알려줘."
)
SCHEMA = "chiron.device-client/1"
AUTH_MARKER = ".chiron-client-test.json"


def prepare_profile(path, client):
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    save(path / AUTH_MARKER, {"purpose": "chiron-native-client-test", "client": client})


def dedicated_profile(path, client):
    if path is None or not path.is_dir() or path.is_symlink():
        return False
    marker = path / AUTH_MARKER
    try:
        return not marker.is_symlink() and json.loads(marker.read_bytes()) == {
            "purpose": "chiron-native-client-test",
            "client": client,
        }
    except (OSError, ValueError):
        return False


def inputs(commit):
    hashes = verify_device.pin(ROOT, commit)
    return {
        "commit": commit,
        "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest(),
        "panel_sha256": hashes[PANEL],
        "identity_sha256": hashes[IDENTITY],
        "evaluation_sha256": hashes,
    }


def host(device):
    details = verify_device.machine(DEVICES[device])
    return {
        **details,
        "device": device,
        "operator_device_matches_os": details["os_matches"]
        and details["hardware_match"] in {"MATCH", "GUEST_VERIFIED_HOST_OPERATOR_ATTESTED"},
        "ci": details["kind"] == "ci",
    }


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)
        out.write("\n")


def score(trace, identities, answer):
    sessions = {}
    for row in trace:
        calls = sessions.setdefault(row["session"], {})
        if row.get("method") == "tools/list":
            calls["contract"] = set(row["tools"]) == PUBLIC_TOOLS
        elif row.get("tool") in {
            "search_opportunities",
            "get_opportunity",
            "get_opportunity_evidence",
        }:
            calls.setdefault(row["tool"], set()).update(
                key for key in row["ids"] if key in identities
            )
    valid = [s for s in sessions.values() if s.get("contract")]
    any_call = any(any(v for k, v in s.items() if k != "contract") for s in valid)
    ids = set().union(
        *[
            s.get("search_opportunities", set())
            & s.get("get_opportunity", set())
            & s.get("get_opportunity_evidence", set())
            for s in valid
        ]
    )
    matching = sorted(
        key
        for key in ids
        if re.search(r"(?<![0-9a-f])" + re.escape(key) + r"(?![0-9a-f])", answer)
        and any(
            u and re.search(re.escape(u) + r"(?=$|[\s)>\]\"\x27`]|[.,。](?=\s|$))", answer)
            for u in identities[key]
        )
    )
    return {
        "method": "native_cli_with_stdio_receipt",
        "contract": bool(valid),
        "successful_public_call": any_call,
        "linked_ids": sorted(ids),
        "grounded_ids": matching,
    }


def codex_rpc(exe, work, data, env):
    target = work / "codex"
    target.mkdir()
    env = env | {"CODEX_HOME": str(target)}
    (target / "config.toml").write_text(
        'cli_auth_credentials_store = "file"\ncheck_for_update_on_startup = false\n'
        'model_provider = "chiron-offline"\nmodel = "unused"\n[model_providers.chiron-offline]\n'
        'name = "Offline check"\nbase_url = "http://127.0.0.1:1/v1"\nwire_api = "responses"\n'
        "requires_openai_auth = false\n[analytics]\nenabled = false\n",
        encoding="utf-8",
    )
    cmd = [
        exe,
        "mcp",
        "add",
        SERVER,
        "--",
        sys.executable,
        "-I",
        str(ROOT / "run_chiron.py"),
        "--data-dir",
        str(data),
        "mcp",
        "--collection",
    ]
    subprocess.run(cmd, cwd=work, env=env, check=True, capture_output=True, timeout=30)
    # No turn/start. The client itself discovers and calls CHIRON's seven public tools.
    with probe_codex.connection(exe, work, env, SERVER) as (call, observations):
        probe_codex.public_flow(call, observations)
    return {
        "method": "codex_app_server_rpc",
        "tools": observations["advertised_tools"],
        "successful_calls": observations["successful_calls"],
        "public_ids": observations["public_ids"],
        "id_url_sha256": observations["id_url_sha256"],
        "rpc": observations["rpc_handshake_methods"],
    }


def native_turn(cli, exe, work, data, env, auth, interactive, prompt_free_key=False):
    trace = data.parent / "wire.jsonl"
    command = [
        sys.executable,
        "-I",
        str(ROOT / "scripts/client_wire_receipt.py"),
        str(data),
        str(trace),
    ]
    entry = {"command": command[0], "args": command[1:]}
    settings = {"mcpServers": {SERVER: entry}}
    if cli == "claude":
        config = work / "mcp.json"
        save(config, settings)
        env["CLAUDE_CONFIG_DIR"] = str(auth)
        argv = [
            exe,
            "--strict-mcp-config",
            "--mcp-config",
            str(config),
            "--tools",
            "",
            "--no-chrome",
            "--disable-slash-commands",
        ]
        if not interactive:
            argv.extend(["--no-session-persistence", "--output-format", "json", "-p", PROMPT])
    elif cli == "gemini":
        env["GEMINI_CLI_HOME"] = str(auth)
        if prompt_free_key:
            if not sys.stdin.isatty():
                raise ValueError("The unpaid test-project key requires an interactive terminal")
            env["GEMINI_API_KEY"] = getpass.getpass(
                "Gemini unpaid test project key (local, hidden): "
            )
            if not env["GEMINI_API_KEY"]:
                raise ValueError("No test project key provided")
        save(work / ".gemini/settings.json", {**settings, "tools": {"core": []}})
        argv = [exe, "--allowed-mcp-server-names", SERVER]
        if not interactive:
            argv.extend(["--output-format", "json", "-p", PROMPT])
    else:
        env["CODEX_HOME"] = str(auth)
        stem = f"mcp_servers.{SERVER}"
        overrides = [
            "-c",
            f"{stem}.command={json.dumps(command[0], ensure_ascii=False)}",
            "-c",
            f"{stem}.args={json.dumps(command[1:], ensure_ascii=False)}",
        ]
        restrictions = [
            x
            for feature in ("shell_tool", "apps", "plugins", "memories", "computer_use")
            for x in ("--disable", feature)
        ] + ["-c", 'web_search="disabled"']
        argv = (
            [exe, "--sandbox", "read-only", *restrictions, *overrides]
            if interactive
            else [
                exe,
                "exec",
                "--ephemeral",
                "--ignore-user-config",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                *restrictions,
                *overrides,
                PROMPT,
            ]
        )
    answer = ""
    if interactive:
        if not sys.stdin.isatty():
            raise ValueError("Interactive observation requires a terminal")
        print(
            f"공개 표본 전용 검증. 아래 질문을 입력하고 답변 후 클라이언트를 종료하세요.\n{PROMPT}",
            flush=True,
        )
        result = subprocess.run(argv, env=env, cwd=work, timeout=900)
    else:
        # Raw provider output stays local and is discarded. It may contain account or usage metadata.
        with tempfile.TemporaryFile() as out:
            result = subprocess.run(
                argv,
                env=env,
                cwd=work,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.DEVNULL,
                timeout=180,
            )
            if result.returncode == 0 and out.tell() <= 8_000_000:
                out.seek(0)
                output = out.read().decode("utf-8", errors="replace")
                if cli == "codex":
                    answer = output
                else:
                    try:
                        payload = json.loads(output)
                    except ValueError:
                        payload = {}
                    if not isinstance(payload, dict):
                        payload = {}
                    answer = payload.get("response" if cli == "gemini" else "result", "")
                    if (
                        not isinstance(answer, str)
                        or payload.get("error")
                        or payload.get("is_error")
                    ):
                        answer = ""
    rows = [json.loads(line) for line in trace.read_bytes().splitlines()] if trace.exists() else []
    known = {k: (u, o) for k, u, o in json.loads((ROOT / IDENTITY).read_bytes())}
    return score(rows, known, answer) | {
        "public_wire_receipts": rows,
        "answer_sha256": hashlib.sha256(answer.encode()).hexdigest() if answer else None,
        "client_exit": result.returncode,
        "automatic_answer_capture": not interactive,
    }


def state(status, reason):
    return {"status": status, "reason": reason}


def measure(args):
    provenance = inputs(args.commit)
    location = host(args.device)
    try:
        sdk = metadata.version("mcp")
    except metadata.PackageNotFoundError:
        sdk = None
    value = {
        "schema": SCHEMA,
        **provenance,
        "recorded_utc": datetime.now(UTC).isoformat(),
        "device": location,
        "python": platform.python_version(),
        "chiron_version": __version__,
        "mcp_sdk": sdk,
        "client": {"name": args.client, "version": None},
        "model_turn_requested": args.model_session,
        "cost_basis": "operator_confirmed_zero_incremental"
        if args.model_session
        else "no_model_turn",
        "evidence": {},
        "l3": state("BLOCKED", "CLI_NOT_FOUND"),
        "l4": state("NOT_TESTED", "NO_MODEL_TURN"),
    }
    exe = shutil.which(args.client)
    if not exe or not location["operator_device_matches_os"] or location["ci"]:
        if location["ci"] or not location["operator_device_matches_os"]:
            value["l3"] = state("BLOCKED", "TARGET_DEVICE_MISMATCH")
        return value
    if sdk is None:
        value["l3"] = state("BLOCKED", "MCP_SDK_MISSING")
        return value
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="chiron-native-client-") as tmp:
        base = Path(tmp)
        work, data, home = base / "client", base / "public", base / "profile"
        for directory in (work, home):
            directory.mkdir()
        env = environment(home)
        try:
            raw = subprocess.check_output(
                [exe, "--version"], env=env, cwd=work, timeout=15, stderr=subprocess.DEVNULL
            ).decode(errors="replace")
            version = re.search(r"(?<![\d.])\d+\.\d+\.\d+(?:[-+][\w.-]+)?", raw)
            if not version:
                raise ValueError("Unrecognized CLI version")
            value["client"]["version"] = version[0]
            if not args.model_session and args.client != "codex":
                value["l3"] = state("BLOCKED", "NATIVE_TOOL_TURN_REQUIRED")
                return value
            if not initialize(data)["sample_matches"]:
                raise ValueError("Sample restoration failed")
            if args.model_session:
                evidence = native_turn(
                    args.client,
                    exe,
                    work,
                    data,
                    env,
                    args.auth_dir.resolve(),
                    args.interactive,
                    args.prompt_free_gemini_key,
                )
                passed = evidence["successful_public_call"]
                value["l3"] = (
                    state("PASSED", "NATIVE_PUBLIC_RESPONSE")
                    if passed
                    else state("BLOCKED", "NO_VERIFIED_RESPONSE")
                )
                if evidence["grounded_ids"] and evidence["client_exit"] == 0:
                    value["l4"] = state("PASSED", "GROUNDED_NATIVE_ANSWER")
                elif args.interactive and passed:
                    value["l4"] = state("PARTIAL", "FINAL_ANSWER_NOT_CAPTURED")
                else:
                    value["l4"] = state(
                        "FAILED" if passed else "BLOCKED", "NO_GROUNDED_NATIVE_ANSWER"
                    )
            else:
                evidence = codex_rpc(exe, work, data, env)
                value["l3"] = state("PASSED", "NATIVE_PUBLIC_RPC")
            value["evidence"] = evidence
        except (
            AssertionError,
            LookupError,
            TypeError,
            StopIteration,
            OSError,
            TimeoutError,
            ValueError,
            RuntimeError,
            subprocess.SubprocessError,
        ) as exc:
            value["l3"] = state("FAILED", type(exc).__name__)
            if args.model_session:
                value["l4"] = state("BLOCKED", "CLIENT_SESSION_FAILED")
    if inputs(args.commit) != provenance:
        raise ValueError("Inputs changed during the session")
    return value | {"elapsed_ms": round(1000 * (time.monotonic() - started))}


def matrix(provenance, reports):
    cells = {
        (system, name): {"os": system, "client": name, "l3": "NOT_TESTED", "l4": "NOT_TESTED"}
        for system in ("Windows", "Darwin", "Linux")
        for name in CLIENTS
    }
    for row in reports:
        if row.get("schema") != SCHEMA or any(row.get(k) != v for k, v in provenance.items()):
            raise ValueError("Report schema, source, prompt or panel does not match")
        d, client = row["device"], row["client"]["name"]
        if d["ci"] or not d["operator_device_matches_os"]:
            continue
        if d["os"] not in {"Darwin", "Windows", "Linux"} or client not in CLIENTS:
            raise ValueError("Unrecognized target or client")
        cell = cells[d["os"], client]
        evidence = row["evidence"]
        direct = (
            client == "codex"
            and evidence.get("method") == "codex_app_server_rpc"
            and set(evidence.get("tools", [])) == PUBLIC_TOOLS
            and set(evidence.get("successful_calls", {})) == PUBLIC_TOOLS
            and all(type(n) is int and n > 0 for n in evidence.get("successful_calls", {}).values())
            and evidence.get("public_ids") == 218
            and evidence.get("id_url_sha256") == probe_codex.EXPECTED_DIGEST
        )
        wire = (
            evidence.get("method") == "native_cli_with_stdio_receipt"
            and evidence.get("contract")
            and evidence.get("successful_public_call")
        )
        if wire:
            known = {
                key: (canonical, official)
                for key, canonical, official in json.loads((ROOT / IDENTITY).read_bytes())
            }
            checked = score(evidence.get("public_wire_receipts", []), known, "")
            if any(
                checked[k] != evidence[k]
                for k in ("contract", "successful_public_call", "linked_ids")
            ):
                raise ValueError("Session summary disagrees with its public tool-call receipts")
        for level in ("l3", "l4"):
            status = row[level]["status"]
            if status not in {"PASSED", "FAILED", "PARTIAL", "BLOCKED", "NOT_TESTED"}:
                raise ValueError("Unrecognized validation status")
            if status == "PASSED":
                valid = (
                    direct or wire
                    if level == "l3"
                    else (
                        wire
                        and evidence.get("grounded_ids")
                        and set(evidence["grounded_ids"]) <= set(evidence.get("linked_ids", []))
                        and re.fullmatch("[a-f0-9]{64}", evidence.get("answer_sha256") or "")
                        and evidence.get("automatic_answer_capture")
                        and evidence.get("client_exit") == 0
                        and row["l3"]["status"] == "PASSED"
                    )
                )
                if not valid:
                    raise ValueError("A claimed pass lacks native tool evidence")
            # Expose contradictory attempts instead of masking a later failure with an earlier pass.
            attempts = cell.setdefault(level + "_attempts", [])
            attempts.append(
                {
                    "device": d["device"],
                    "version": row["client"]["version"],
                    "status": status,
                    "reason": row[level]["reason"],
                }
            )
            observed = {attempt["status"] for attempt in attempts} - {"NOT_TESTED"}
            if {"FAILED", "PASSED"} <= observed:
                cell[level] = "PARTIAL"
            else:
                cell[level] = next(
                    (
                        result
                        for result in ("FAILED", "PASSED", "PARTIAL", "BLOCKED")
                        if result in observed
                    ),
                    "NOT_TESTED",
                )
    return {
        "schema": "chiron.client-matrix/1",
        **provenance,
        "cells": list(cells.values()),
        "l3_passed": sum(c["l3"] == "PASSED" for c in cells.values()),
        "l4_passed": sum(c["l4"] == "PASSED" for c in cells.values()),
        "denominator": 9,
    }


def main():
    if not __debug__:
        sys.exit("Assertions are required for the native Codex contract check")
    if sys.argv[1:2] == ["prepare-profile"]:
        init = argparse.ArgumentParser(description="Create an empty client-specific test profile")
        init.add_argument("--client", required=True, choices=CLIENTS)
        init.add_argument("--auth-dir", type=Path, required=True)
        args = init.parse_args(sys.argv[2:])
        prepare_profile(args.auth_dir, args.client)
        return 0
    aggregate = sys.argv[1:2] == ["matrix"]
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--commit", required=True)
    p.add_argument("--output", required=True, type=Path)
    if aggregate:
        p.add_argument("reports", nargs="+", type=Path)
        p.add_argument("--require-all", action="store_true")
        a = p.parse_args(sys.argv[2:])
        value = matrix(inputs(a.commit), (json.loads(f.read_bytes()) for f in a.reports))
    else:
        p.add_argument("--device", choices=DEVICES, required=True)
        p.add_argument("--client", choices=CLIENTS, required=True)
        p.add_argument("--model-session", action="store_true")
        p.add_argument("--confirm-zero-cost", action="store_true")
        p.add_argument("--prompt-free-gemini-key", action="store_true")
        p.add_argument(
            "--auth-dir", type=Path, help="Dedicated, pre-authorized native client profile"
        )
        p.add_argument(
            "--interactive",
            action="store_true",
            help="Observe manual approvals in the actual client",
        )
        a = p.parse_args()
        if a.model_session and not (
            a.confirm_zero_cost and dedicated_profile(a.auth_dir, a.client)
        ):
            p.error(
                "A model session needs a dedicated auth directory and confirmation of zero incremental cost"
            )
        if a.prompt_free_gemini_key and (a.client != "gemini" or not a.model_session):
            p.error(
                "The local Gemini key prompt is available only for an approved Gemini model session"
            )
        if a.interactive and not a.model_session:
            p.error("Interactive mode requires explicit model-session consent")
        if a.output.resolve().is_relative_to(ROOT):
            p.error("Place the new report outside the checkout")
        if a.output.exists():
            p.error("Use a new report filename for each run")
        value = measure(a)
    save(a.output, value)
    print(
        json.dumps(
            {
                key: value[key]
                for key in (
                    ("l3_passed", "l4_passed", "denominator")
                    if aggregate
                    else ("client", "l3", "l4")
                )
            },
            ensure_ascii=False,
        )
    )
    if not aggregate:
        return int(
            value["l3"]["status"] != "PASSED"
            or (a.model_session and value["l4"]["status"] != "PASSED")
        )
    return int(a.require_all and (value["l3_passed"] < 9 or value["l4_passed"] < 9))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        verify_device.CheckError,
        FileExistsError,
        ValueError,
        subprocess.CalledProcessError,
    ) as error:
        raise SystemExit(str(error)) from None
