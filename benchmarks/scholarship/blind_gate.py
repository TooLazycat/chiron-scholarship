"""Add an independently recorded, rule-blind model arm to a preregistered RC4 A/B/D comparison."""

import argparse
import json
import tempfile
from pathlib import Path

if __package__:
    from . import evaluate, neutral_packet, rc4_gate
else:
    import evaluate
    import neutral_packet
    import rc4_gate


def fingerprint():
    return {p.name: evaluate.sha(p) for p in (Path(__file__), Path(neutral_packet.__file__))}


def same(left, right):
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def body_scope(packet):
    return [
        {k: row[k] for k in ("id", "title", "official_url", "body", "attachments")}
        for row in packet["notices"]
    ]


def freeze(args):
    common, digest = evaluate.read_snapshot(args.base_lock)
    if digest != args.base_sha256 or common.get("schema") != "chiron.rc4-independent-gate/1":
        raise ValueError("Use the custodian's stored base lock")
    data, input_hash = evaluate.read_snapshot(args.input)
    neutral, neutral_hash = evaluate.read_snapshot(args.packet)
    assisted, assisted_hash = evaluate.read_snapshot(args.hybrid_packet)
    if (
        common["input_sha256"] != input_hash
        or assisted_hash != common["packet_sha256"]
        or not same(neutral, neutral_packet.prepare(args.input))
        or not same(body_scope(assisted), body_scope(neutral))
        or not same(data["synthetic_profiles"], assisted["synthetic_profiles"])
    ):
        raise ValueError(
            "Both arms require identical documents, attachments and synthetic profiles; C must be neutral"
        )
    c_prompt = evaluate.sha(args.prompt)
    if c_prompt == common["prompt_sha256"] or neutral_hash == assisted_hash:
        raise ValueError("Two separate prompts and packets are required")
    return {
        "schema": "chiron.rc4-standalone-comparison-lock/1",
        "base_sha256": digest,
        "standalone_packet_sha256": neutral_hash,
        "standalone_prompt_sha256": c_prompt,
        "harness_sha256": fingerprint(),
    }


def grade(args):
    contract, digest = evaluate.read_snapshot(args.lock)
    common, base_sha = evaluate.read_snapshot(args.base_lock)
    if (
        digest != args.lock_sha256
        or contract.get("schema") != "chiron.rc4-standalone-comparison-lock/1"
        or contract["base_sha256"] != base_sha
        or contract["harness_sha256"] != fingerprint()
    ):
        raise ValueError("Blind comparison differs from the retained lock")
    if not args.C and not any((args.A, args.B, args.D)):
        raise ValueError("Supply at least one measured arm")

    # The historical scorer stays fixed. Each invocation sees only one recording and its own prompt.
    def options(lock, lock_sha, arms, recording, response):
        return argparse.Namespace(
            input=args.input,
            gold=args.gold,
            lock=lock,
            lock_sha256=lock_sha,
            recording=recording,
            response=response,
            **{arm: getattr(args, arm) if arm in arms else None for arm in rc4_gate.ARMS},
        )

    report = {}
    responses = {}
    if any((args.A, args.B, args.D)):
        report = rc4_gate.compare(
            options(args.base_lock, base_sha, "ABD", args.d_recording, args.d_response)
        )
        responses["D"] = report["raw_response_sha256"]
    if args.C:
        if not args.c_response or not args.c_recording:
            raise ValueError("C requires its own original model response and recording")
        raw = evaluate.read(args.c_response)
        if any(
            not isinstance(row, dict) or set(row) != {"official_url", "fields", "decisions"}
            for row in raw.values()
        ):
            raise ValueError("Standalone C only returns official URL, fields and decisions")
        predicted = evaluate.read(args.C)["records"]
        keys = ("official_url", "fields", "decisions")
        if raw.keys() != predicted.keys() or any(
            not same(row, {k: predicted[notice].get(k) for k in keys})
            for notice, row in raw.items()
        ):
            raise ValueError("Standalone prediction does not reproduce the raw answer")
        c_lock = dict(
            common,
            prompt_sha256=contract["standalone_prompt_sha256"],
            packet_sha256=contract["standalone_packet_sha256"],
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "standalone.lock.json"
            path.write_text(json.dumps(c_lock, sort_keys=True), encoding="utf-8")
            result = rc4_gate.compare(
                options(path, evaluate.sha(path), "C", args.c_recording, args.c_response)
            )
        if report:
            report["arms"]["C"] = result["arms"]["C"]
        else:
            report = result
        responses["C"] = result["raw_response_sha256"]
    report.pop("raw_response_sha256")
    report.update(
        schema="chiron.rc4-standalone-comparison/1",
        lock_sha256=digest,
        base_sha256=base_sha,
        raw_response_sha256_by_arm=responses,
        C="standalone model, no selected segments or rule roles",
        D="RC4 model-assisted verification, separate recording",
    )
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--packet", type=Path, required=True)
    f.add_argument("--hybrid-packet", type=Path, required=True)
    f.add_argument("--prompt", type=Path, required=True)
    f.add_argument("--base-sha256", required=True)
    g = sub.add_parser("compare")
    g.add_argument("--lock", type=Path, required=True)
    g.add_argument("--lock-sha256", required=True)
    g.add_argument("--gold", type=Path, required=True)
    for arm in rc4_gate.ARMS:
        g.add_argument("--" + arm.lower(), dest=arm, type=Path)
    for key in ("c-recording", "c-response", "d-recording", "d-response"):
        g.add_argument("--" + key, type=Path)
    for cmd in (f, g):
        cmd.add_argument("--input", type=Path, required=True)
        cmd.add_argument("--base-lock", type=Path, required=True)
        cmd.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    answer = freeze(args) if args.action == "freeze" else grade(args)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(answer, output, indent=2, ensure_ascii=False)
        output.write("\n")


if __name__ == "__main__":
    main()
