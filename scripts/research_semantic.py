"""Replay the bounded exchange on the registered tuning-v2 packet only."""

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import research_tuning as tuning  # noqa: E402
from score_semantic_review import score  # noqa: E402

from chiron.collectors.extraction import extract_detail  # noqa: E402
from chiron.core import Record, Source, digest  # noqa: E402
from chiron.eligibility import check_condition  # noqa: E402
from chiron.qualifications import qualification_snapshot  # noqa: E402
from chiron.semantic_relations import verified_relations  # noqa: E402
from chiron.semantic_review import PROMPT, host_task, inspect_response  # noqa: E402

SECTIONS = ROOT / "verification/generalization-1206/sections"
HOST = ROOT / "verification/semantic-042/host"
MANIFEST = "93f1c160a3830c2f1ab28642fcdcb686af23d1691b07b82fd974abf1daf0c7ba"
REFERENCE = "b37e69d736d03b97385a499a323ac88c61ff4be44ce2f1eac866e672640e4b2f"
MODES = ("rules", "host", "hybrid")


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def exchange(cases):
    responses = []
    batches = []
    for i in range(2):
        group = cases[10 * i : 10 * i + 10]
        tasks = [host_task(c) for c in group]
        data = encoded({"prompt": PROMPT, "tasks": tasks})
        raw = (HOST / f"output{i}.json").read_bytes()
        rows = json.loads(raw, object_pairs_hook=tuning.unique_keys)
        if [r["task_sha256"] for r in rows] != [t["task_sha256"] for t in tasks]:
            raise ValueError("응답과 요청의 판본 또는 순서가 다릅니다.")
        responses.extend(rows)
        batches.append({"request_sha256": tuning.sha(data), "response_sha256": tuning.sha(raw)})
    return batches, responses


def bind(packet):
    manifest = tuning.trusted_json(packet / "manifest.json", MANIFEST)
    cases, profiles = tuning.register(
        manifest, packet / "inputs.json", packet / "profiles.json", "tuning"
    )
    receipt = tuning.sha((packet.parent / "FAMILY-RECEIPT.md").read_bytes())
    if receipt != manifest["custodian_family_check"]["receipt_sha256"]:
        raise ValueError("출처 계열 확인서가 다릅니다.")
    product = tuning.product_identity()
    if product["source_dirty"] or subprocess.check_output(
        [
            "git",
            "-C",
            str(ROOT),
            "status",
            "--porcelain",
            "--",
            "scripts",
            "verification/semantic-042/host",
            "verification/generalization-1206/sections",
            "docs/READINESS-CONTRACT-DRAFT-2.md",
        ]
    ):
        raise ValueError("등록할 제품과 실행기를 먼저 커밋하세요.")
    batches, responses = exchange(cases)
    binding = dict(
        schema="chiron.semantic-replay/1",
        policy="off",
        partition="tuning",
        product=product,
        manifest_sha256=MANIFEST,
        family_receipt_sha256=receipt,
        reference_sha256=REFERENCE,
        prompt_sha256=digest(PROMPT),
        batches=batches,
        modes=list(MODES),
        files={
            p.name: tuning.sha(p.read_bytes())
            for p in (
                Path(__file__),
                Path(__file__).with_name("score_semantic_review.py"),
                SECTIONS / "score_sections.py",
            )
        },
    )
    return binding, cases, profiles, responses, manifest


def capture(case):
    meta, url = case["source"], case["url"]
    source = Source(
        meta["id"],
        meta["name"],
        "external",
        "https://" + urlsplit(url).netloc + "/",
        "research-study",
        official=meta["official"],
    )
    return extract_detail(
        Record(case["id"], url, case["title"], ("scholarship",), url),
        case["body"],
        source=source,
        content_type=case["content_type"],
        reference_date=tuning.instant(case["observed_at"]).date(),
    )


def leaves(tree):
    if tree:
        if "kind" in tree:
            yield tree
        else:
            for child in tree["conditions"]:
                yield from leaves(child)


def predict_one(case, panel, response, section):
    baseline = tuning.execute(case, panel, "tuning", "off", document_review=True)
    detail = capture(case)
    review = inspect_response(case, detail, response)
    relation = verified_relations(
        detail, applicant_group=case["applicant_group"], source_body=case["body"]
    )
    # This exchange has no attachment payload. A missing scope cannot be closed by the host.
    if case["attachments"] or detail.attachments:
        relation = {
            "expression": None,
            "exceptions": [],
            "blockers": ["ATTACHMENT_SCOPE_UNRESOLVED"],
        }
    if (
        section["invalid"]
        or section["body_sha256"] != case["body_sha256"]
        or section["id"] != case["id"]
    ):
        raise ValueError("본문 행 바인딩 오류")
    # One real default-policy run shared by all arms. Local evidence is never a rejection proof.
    shared = {"decisions": baseline["decisions"], "applicant_group": case["applicant_group"]}
    groups = {
        "rules": shared
        | {
            "selected": section["selected"],
            "atoms": list(leaves(baseline["expression"])),
            "expression": baseline["expression"],
            "exceptions": baseline["exceptions"],
        }
    }
    for mode, items in (("host", review["candidates"]), ("hybrid", review["observations"])):
        groups[mode] = shared | {
            "selected": sorted({x["line"] for x in items}),
            "atoms": [x["rule"] for x in items],
            "expression": None,
            "exceptions": [],
        }
    # Even a well-typed host tree has no authority. Only independent publisher binding counts.
    groups["hybrid"].update(expression=relation["expression"], exceptions=relation["exceptions"])
    instant = tuning.instant(case["as_of"])
    statuses = Counter(
        check_condition(x["rule"], qualification_snapshot(p["fields"], instant))
        for x in review["observations"]
        for p in panel.values()
    )
    return groups, {
        "review_available": section["review"],
        "raw_claims": len(response["claims"]),
        "typed_claims": len(review["candidates"]),
        "local_claims": len(review["observations"]),
        "proposed_trees": int(review["proposed_tree"] is not None),
        "local_checks": dict(statuses),
        "reasons": review["reasons"],
        "observations": review["observations"],
        "blockers": relation["blockers"],
    }


def predict(cases, profiles, responses):
    sys.path.insert(0, str(SECTIONS))
    from score_sections import predict_one as select

    outputs = {name: {} for name in MODES}
    audit = {}
    for case, response in zip(cases, responses, strict=True):
        key = case["id"]
        groups, audit[key] = predict_one(
            case, profiles[key], response, select(case, "candidate", "contiguous")
        )
        for name in MODES:
            outputs[name][key] = groups[name]
    return {"outputs": outputs, "audit": audit}


def evaluate(packet, manifest, frozen, cases, profiles):
    outputs, audit = frozen["outputs"], frozen["audit"]
    ids = {c["id"] for c in cases}
    if (
        outputs.keys() != set(MODES)
        or audit.keys() != ids
        or any(
            rows.keys() != ids
            or any(
                row["decisions"].keys() != profiles[k].keys()
                or row["decisions"] != outputs["rules"][k]["decisions"]
                for k, row in rows.items()
            )
            for rows in outputs.values()
        )
    ):
        raise ValueError("등록 대상 또는 기본 정책 판정이 일치하지 않습니다.")
    reference = tuning.trusted_json(SECTIONS / "reference.json", REFERENCE)
    gold = tuning.trusted_json(packet / "gold.json", manifest["gold_sha256"])
    counts = {
        key: sum(r[key] for r in audit.values())
        for key in (
            "review_available",
            "raw_claims",
            "typed_claims",
            "local_claims",
            "proposed_trees",
        )
    }
    for key in ("reasons", "local_checks"):
        counts[key] = dict(sum((Counter(r[key]) for r in audit.values()), Counter()))
    return {"counts": counts, **{name: score(gold, outputs[name], reference) for name in MODES}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("register", "predict", "score"))
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--registration-sha256")
    parser.add_argument("--predictions-sha256")
    args = parser.parse_args()
    binding, cases, profiles, responses, manifest = bind(args.packet)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    if args.phase == "register":
        name, result = "registration", binding
    else:
        if tuning.trusted_json(out / "registration.json", args.registration_sha256) != binding:
            raise ValueError("등록 후 실행 조건이 변경됐습니다.")
        if args.phase == "predict":
            name, result = (
                "predictions",
                {
                    "registration_sha256": args.registration_sha256,
                    **predict(cases, profiles, responses),
                },
            )
        else:
            frozen = tuning.trusted_json(out / "predictions.json", args.predictions_sha256)
            if frozen["registration_sha256"] != args.registration_sha256:
                raise ValueError("예측 등록 지문이 일치하지 않습니다.")
            name, result = (
                "scores",
                {
                    "registration_sha256": args.registration_sha256,
                    "predictions_sha256": args.predictions_sha256,
                    **evaluate(args.packet, manifest, frozen, cases, profiles),
                },
            )
    data = encoded(result)
    with (out / f"{name}.json").open("xb") as fp:
        fp.write(data)
    print(tuning.sha(data))


if __name__ == "__main__":
    main()
