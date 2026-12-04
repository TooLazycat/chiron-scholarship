"""Replay original LLM documents and exercise CHIRON's installed stdio API on the same roles."""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

import study

ROOT = study.PARENT.parents[1]


def score_model(folder, *, original):
    recorded = study.read_json(study.PARENT / "general-document-packet" / "receipt.json")
    source_path = study.PARENT / "general-document-packet" / "source.json"
    content = study.read_json(source_path)["tasks"]
    answers = {
        job: {"q1": docs["cover_letter"][4], "q2": docs["cover_letter"][6]}
        for job, docs in content.items()
    }
    result = study.score(folder, arm="B", answers=answers)
    if original and result["files_sha256"] != recorded["files"]:
        raise ValueError("Original model documents and historical receipt do not match")
    for job, documents in content.items():
        for kind, lines in documents.items():
            for fmt in study.RUBRIC["formats"]:
                actual = study.read_file(folder / job / f"{kind}.{fmt}")
                if study.compact(actual) != study.compact("".join(lines)):
                    raise ValueError("Model document content differs from the frozen source text")
    return result | {
        "origin": (
            "Existing independent general-model document generation. Original bytes reopened, no new model call."
            if original
            else "New files rendered from the frozen independent model response. Full text verified; this is not a new model call or a reproduction of original package bytes."
        ),
        "archived_response_text_sha256": study.sha(source_path.read_bytes()),
        "prior_file_receipt_sha256": study.sha(
            (study.PARENT / "general-document-packet" / "receipt.json").read_bytes()
        ),
        "historical_scope": "Both tasks and portfolio match the fixture. The newly standardized full workflow prompt and human observation were not used in the historical run.",
    }


@asynccontextmanager
async def connect(data_dir, credential_file):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        cwd=str(ROOT),
        args=[str(ROOT / "run_chiron.py"), "--data-dir", str(data_dir), "mcp", "--personal"],
        env={"CHIRON_TOKEN_FILE": str(credential_file)},
    )
    async with stdio_client(params) as pipes, ClientSession(*pipes) as session:
        await session.initialize()
        yield session


async def prepare(client, arguments):
    res = await client.call_tool("prepare_application_packet", arguments)
    if res.isError:
        raise ValueError(f"Workflow tool returned an error: {res.content}")
    return res.structuredContent


async def run_current(temp):
    sys.path.insert(0, str(study.PARENT))
    import evaluate

    from chiron.copilot_access import set_client_access

    service, owner, copilot = evaluate.setup(temp)
    token_file = temp / "study-client.token"
    service.memory.grant_client(owner, "codex", "read_write", token_file)
    set_client_access(service.memory, owner, "codex", "prepare")
    output = temp / "submitted-to-local-review"
    summaries, answers, snapshots = {}, {}, {}
    async with connect(service.data_dir, token_file) as client:
        contract = {tool.name: tool for tool in (await client.list_tools()).tools}
        if "prepare_application_packet" not in contract:
            raise ValueError("Approved client cannot discover prepare_application_packet")
        for job, task in study.JOBS.items():
            args = {"key": job, "notice_text": evaluate.notice(task), "synthetic": True}
            start = time.perf_counter()
            result = await prepare(client, args)
            seconds = time.perf_counter() - start
            status = copilot.status(result["id"])
            folder = output / job
            folder.mkdir(parents=True)
            snapshots[job] = {}
            for doc in result["documents"]:
                path = Path(doc["path"])
                target = folder / f"{doc['kind']}.{doc['format']}"
                shutil.copyfile(path, target)
                if study.sha(target.read_bytes()) != doc["sha256"]:
                    raise ValueError("Output document hash mismatch")
                snapshots[job][target.name] = doc["sha256"]
            answers[job] = status["packet"]["answers"]
            summaries[job] = {
                "request": study.REQUEST,
                "notice_sha256": study.sha(args["notice_text"].encode()),
                "id": result["id"],
                "state": result["state"],
                "version": result["version"],
                "response_seconds_machine_only": round(seconds, 3),
                "offline_review_page_exists": bool(
                    result.get("review_file") and Path(result["review_file"]).is_file()
                ),
                "eligibility": status["eligibility"]["status"],
                "issues": [v if isinstance(v, str) else v["code"] for v in status["issues"]],
                "packet_document_count": len(snapshots[job]),
            }
    async with connect(service.data_dir, token_file) as reopened:
        for job, saved in summaries.items():
            result = await prepare(reopened, {"key": saved["id"]})
            actual = {f"{f['kind']}.{f['format']}": f["sha256"] for f in result["documents"]}
            saved["fresh_stdio_session_resumes_identical_revision_and_files"] = (
                result["state"] == saved["state"]
                and result["version"] == saved["version"]
                and actual == snapshots[job]
            )
    score = study.score(output, arm="C", answers=answers)
    if not all(
        item["fresh_stdio_session_resumes_identical_revision_and_files"]
        and item["offline_review_page_exists"]
        for item in summaries.values()
    ):
        raise ValueError("Workflow replay or local review failed")
    source_digests = {}
    for rel in (
        "application_workflow",
        "application_copilot",
        "copilot_access",
        "application_documents",
        "application_render",
        "application_polish",
        "adaptive_writing",
        "career_matching",
        "job_application",
        "integrations/mcp_server",
        "integrations/copilot_mcp",
    ):
        src = ROOT / "src" / "chiron" / (rel + ".py")
        source_digests[rel] = hashlib.sha256(src.read_bytes()).hexdigest()
    # Include packaged data and migrations alongside code in a content-only fingerprint.
    names = (
        subprocess.check_output(
            ["git", "ls-files", "-c", "-o", "--exclude-standard", "-z", "--", "src/chiron"],
            cwd=ROOT,
        )
        .decode()
        .split("\0")
    )
    files = {
        name: study.sha((ROOT / name).read_bytes())
        for name in sorted(set(filter(None, names)))
        if (ROOT / name).is_file()
    }
    fingerprint = study.sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
    return score | {
        "product_source": {
            "files": len(files),
            "source_path": "src/chiron",
            "file_map_sha256": fingerprint,
        },
        "origin": "Fresh local MCP stdio over two separate processes and an explicitly granted synthetic account. Scripted tool choice; request text describes the study instruction.",
        "workflow": summaries,
        "source_files_sha256": source_digests,
        "clock_scope": "Machine latency of the first prepare call, excludes account/portfolio setup, browser, user review and subsequent resume. Each company received one first call.",
        "external_site_operations": 0,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    b = sub.add_parser(
        "general-model", help="Verify first-generation files against the historical manifest"
    )
    b.add_argument(
        "folder",
        type=Path,
        help="Original temporary or archived model output, containing wave/ and desk/",
    )
    b.add_argument("out", type=Path)
    rb = sub.add_parser(
        "rebuild-general-model",
        help="Rebuild portable files from the frozen model response; never overwrite the original",
    )
    rb.add_argument(
        "--font", type=Path, required=True, help="Local embeddable Korean TrueType font"
    )
    rb.add_argument("out", type=Path)
    c = sub.add_parser("copilot")
    c.add_argument("out", type=Path)
    args = cli.parse_args()
    if args.action == "general-model":
        study.dump(score_model(args.folder, original=True), args.out)
    elif args.action == "rebuild-general-model":
        with tempfile.TemporaryDirectory(prefix="chiron-model-replay-") as folder:
            dest = Path(folder)
            for name in ("build.py", "source.json"):
                shutil.copyfile(study.PARENT / "general-document-packet" / name, dest / name)
            if not args.font.is_file():
                cli.error("Choose an installed Korean TrueType font")
            subprocess.run(
                [sys.executable, str(dest / "build.py")],
                check=True,
                env={
                    **os.environ,
                    "APPLICATION_FONT": str(args.font.resolve()),
                    "APPLICATION_FONT_NAME": args.font.stem,
                },
            )
            study.dump(score_model(dest, original=False), args.out)
    else:
        with tempfile.TemporaryDirectory(prefix="chiron-workflow-study-") as folder:
            study.dump(asyncio.run(run_current(Path(folder))), args.out)
