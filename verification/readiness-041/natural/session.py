"""합성 로컬 MCP 세션을 구성하고 실제 모델의 요청과 표준입출력 응답을 기록한다."""

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from chiron.collectors.extraction import extract_detail  # noqa: E402
from chiron.qualification_access import set_qualification_access  # noqa: E402
from chiron.qualification_service import evaluate_opportunity_readiness  # noqa: E402
from chiron.service import Chiron  # noqa: E402
from tests.support import notice, scan, source  # noqa: E402


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(data):
    return hashlib.sha256(canonical(data).encode()).hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def seed(folder):
    folder.mkdir(mode=0o700)
    engine = Chiron(folder / "data")
    owner_path = folder / "owner.key"
    engine.memory.create_account(owner_path)
    owner = owner_path.read_text().strip()
    engine.memory.grant_client(owner, "study", "read_write", folder / "client.key")
    set_qualification_access(engine.memory, owner, "study", "write")
    engine.memory.put_profile(owner, {"enrollment": "enrolled"}, expected_version=0)
    for i, (name, semester, status, amount) in enumerate(
        (
            ("단비 장학금", "2026-1", "received", 200000),
            ("잎새 장학금", "2026-1", "selected", 340000),
            ("봄비 장학금", "2026-2", "received", 280000),
        )
    ):
        engine.memory.put_qualification_record(
            owner,
            f"support-{i}",
            {
                "kind": "scholarship",
                "name": name,
                "details": {
                    "term": semester,
                    "award_status": status,
                    "amount": amount,
                },
            },
            expected_version=0,
            confirmed=True,
        )
    ids = {}
    for number, title in enumerate(("새봄 장학금", "여울 장학금")):
        item = notice(f"grant-{number}", title=title)
        text = (
            f"{title}\n지원 자격: 재학생\n필수 조건: 학과 추천 필수\n"
            "신청 요건은 상기 두 개가 전부이며 추가 조건 및 제외 대상과 첨부 파일은 없음."
        )
        record = extract_detail(item, text, source=source(), content_type="text/plain").record
        engine.public.apply([scan(record)])
        ids[title] = record.key
    save(folder / "ids.json", ids)


def snapshot(folder):
    engine = Chiron(folder / "data")
    owner = (folder / "owner.key").read_text().strip()
    states = {}
    for title, key in json.loads((folder / "ids.json").read_text()).items():
        result = evaluate_opportunity_readiness(engine, owner, key)
        states[title] = {
            "status": result["status"],
            "versions": [
                row["tracking_version"] for row in result["requirements"] if row["trackable"]
            ],
        }
    records = engine.memory.qualification_records(owner)["records"]
    return {
        "training": [
            {k: r[k] for k in ("id", "version", "name", "details")}
            for r in records
            if r["kind"] == "training"
        ],
        "states": states,
    }


async def interact(folder, command, payload):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    config = StdioServerParameters(
        command=sys.executable,
        cwd=ROOT,
        args=[str(ROOT / "run_chiron.py"), "--data-dir", str(folder / "data"), "mcp", "--personal"],
        env={
            "CHIRON_TOKEN": (folder / "client.key").read_text().strip(),
            "PYTHONDONTWRITEBYTECODE": "1",
        },
    )
    async with stdio_client(config) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        if command in {"catalog", "schema"}:
            tools = (await session.list_tools()).tools
            catalog = {tool.name: [tool.description, tool.inputSchema] for tool in tools}
            if command == "catalog":
                save(folder / "catalog.json", catalog)
                return {name: info[0].splitlines()[0] for name, info in catalog.items()}
            return {name: catalog[name] for name in payload["names"]}
        name, args = payload["name"], payload["arguments"]
        result = await session.call_tool(name, args)
        value = (
            result.structuredContent
            if not result.isError
            else [item.text for item in result.content]
        )
        return {"name": name, "arguments": args, "is_error": result.isError, "result": value}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "command", choices=["seed", "catalog", "schema", "call", "turn", "reply", "snapshot"]
    )
    options = parser.parse_args()
    folder, command = options.folder, options.command
    if command == "seed":
        seed(folder)
        return
    turn_file = folder / "turn.json"
    turn = json.loads(turn_file.read_text()) if turn_file.exists() else 0
    prompts = json.loads((HERE / "turns.json").read_text())
    if command == "turn":
        print(prompts[turn] if turn < len(prompts) else "끝")
        return
    if command == "snapshot":
        print(canonical(snapshot(folder)))
        return
    payload = json.load(sys.stdin) if command in {"schema", "call", "reply"} else {}
    if command == "reply":
        assert set(payload) == {"text"} and turn < len(prompts)
        event = {"turn": turn + 1, "reply": payload["text"], "after": snapshot(folder)}
        save(turn_file, turn + 1)
        shown = "다음 사용자 발화를 읽으세요." if turn + 1 < len(prompts) else "끝"
    else:
        shown = asyncio.run(interact(folder, command, payload))
        if command != "call":
            print(canonical(shown))
            return
        event = {"turn": turn + 1, **shown}
    with (folder / "events.jsonl").open("a", encoding="utf-8") as log:
        print(canonical(event), file=log)
    print(canonical(shown))


if __name__ == "__main__":
    main()
