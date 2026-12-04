"""Verify exact model packets and raw responses, then replay and score with no model calls."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from reproduce import BENCH, GOLD, INPUT, STUDY, TEAM, checkout, sha

HERE = Path(__file__).resolve().parent


def body_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def replay(workdir):
    observations = json.loads((HERE / "model-observations.json").read_bytes())
    code = workdir / "engines"
    team = checkout(code, TEAM)
    engine = checkout(code, observations["engine_commit"])
    inp = team / STUDY / INPUT
    gold = team / STUDY / GOLD
    data = json.loads(inp.read_bytes())
    targets = {}
    for case in data["cases"]:
        if case.get("attachments"):
            raise ValueError("This fixed replay expects zero captured attachments")
        targets[case["id"]] = case["official_url"]
    cases = [
        {k: case[k] for k in ("id", "title", "official_url", "body", "content_type")}
        | {"body_locator": "text line N (one-based newline count in body)", "attachments": []}
        for case in data["cases"]
    ]
    c_payload = {
        "input_sha256": sha(inp),
        "notices": cases,
        "synthetic_profiles": data["synthetic_profiles"],
    }
    d_payload = json.loads((workdir / "candidate-tasks.json").read_bytes())
    for arm, payload in (("C", c_payload), ("D", d_payload)):
        expected = observations["hashes"][arm]
        p = HERE / (arm + "-raw.json")
        recorded = HERE / (arm + "-recording.json")
        raw = json.loads(p.read_bytes())
        if (
            sha(p) != expected["raw_output_sha256"]
            or sha(HERE / (arm + "-instructions.md")) != expected["prompt_sha256"]
            or sha(recorded) != expected["recording_sha256"]
            or hashlib.sha256(body_bytes(payload)).hexdigest() != expected["packet_sha256"]
        ):
            raise ValueError(f"{arm} request or response hash mismatch")
        if arm == "D" and set(raw) != set(payload):
            raise ValueError("D response keys differ from the five requested tasks")
        records = (
            raw
            if arm == "C"
            else {
                key: {"official_url": url, "proposal": raw[key]["proposal"] if key in raw else None}
                for key, url in targets.items()
            }
        )
        if records != json.loads(recorded.read_bytes())["records"]:
            raise ValueError("Wrapped predictions differ from the original raw responses")
        (workdir / (arm + "-model-input.json")).write_bytes(body_bytes(payload))
        pred = workdir / (arm + "-model-predictions.json")
        score = workdir / (arm + "-model-score.json")
        cmd = [
            sys.executable,
            engine / BENCH / "evaluate.py",
            "predict",
            "--method",
            "llm" if arm == "C" else "hybrid",
            "--engine-root",
            engine,
            "--input",
            inp,
            "--recording",
            recorded,
            "--output",
            pred,
            "--experiment-id",
            "team21-development-frozen",
        ]
        if arm == "D":
            cmd.append("--product-notice-identity")
        subprocess.run(cmd, check=True)
        subprocess.run(
            [
                sys.executable,
                team / BENCH / "evaluate.py",
                "score",
                "--input",
                inp,
                "--gold",
                gold,
                "--predictions",
                pred,
                "--output",
                score,
            ],
            check=True,
        )
        summary = json.loads(
            subprocess.check_output([sys.executable, team / STUDY / "team_metrics.py", score])
        )
        published = json.loads((HERE / (arm + "-scores.json")).read_bytes())["official"]
        if summary != published:
            raise ValueError("The frozen scorer did not reproduce the reported model results")
        print(arm, summary["decision_accuracy"], expected["raw_output_sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workdir",
        type=Path,
        required=True,
        help="Directory from reproduce.py with --native-task-evaluator at the frozen commit",
    )
    replay(parser.parse_args().workdir.resolve())
