"""완료된 합성 세션에서 도구 계약, 모델 응답과 실제 stdio 호출만 내보낸다."""

import argparse
import json
from pathlib import Path

from session import HERE, digest, save


def capture(folder):
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]
    turns = json.loads((HERE / "turns.json").read_text())
    contract = json.loads((HERE / "contract.json").read_text())
    catalog = json.loads((folder / "catalog.json").read_text())
    if [e["turn"] for e in events if "reply" in e] != list(range(1, len(turns) + 1)):
        raise ValueError("모든 발화의 응답이 순서대로 있어야 합니다.")
    used = {event["name"] for event in events if "name" in event}
    return {
        "data_origin": "synthetic",
        "runtime": "ChatGPT Work 독립 세션에서 고른 도구와 실제 로컬 stdio MCP 응답",
        "turns_sha256": digest(turns),
        "contract_sha256": digest(contract),
        "catalog_sha256": digest(catalog),
        "offered_tool_digests": {name: digest(tool) for name, tool in catalog.items()},
        "used_tool_contracts": {name: catalog[name] for name in sorted(used)},
        "events_sha256": digest(events),
        "events": events,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("synthetic_session", type=Path)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args()
    save(arguments.output, capture(arguments.synthetic_session))
