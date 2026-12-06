"""튜닝 자료를 예측과 채점 단계로 나눠 오프라인에서 실행한다."""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from research_metrics import aggregate, bound_rule, decision_counts, unique_keys  # noqa: E402

from chiron.collectors.attachments import parse_attachment  # noqa: E402
from chiron.collectors.extraction import extract_attachment, extract_detail  # noqa: E402
from chiron.core import ChironError, Health, Record, Scan, Source, canonical_url  # noqa: E402
from chiron.readiness import assess_readiness  # noqa: E402
from chiron.research_extraction import DOCUMENT_TASK, document_review_task  # noqa: E402
from chiron.service import Chiron  # noqa: E402

INVENTORY = ROOT / "verification/eligibility-generalization/metrics/partitions.json"
EXPECTED_SPLITS = {"development", "historical_independent", "new_independent"}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def trusted_json(path, checksum):
    raw = path.read_bytes()
    if sha(raw) != checksum:
        raise ValueError(f"등록한 파일 지문 불일치: {path.name}")
    return json.loads(raw, object_pairs_hook=unique_keys)


def instant(text):
    result = datetime.fromisoformat(text)
    if result.utcoffset() is None:
        raise ValueError("시각의 UTC 오프셋이 필요합니다.")
    return result


def register(manifest, inputs_path, profiles_path, mode):
    if (
        mode not in {"tuning", "synthetic"}
        or manifest["schema"] != "chiron.research-tuning-manifest/1"
        or manifest["partition"] != mode
    ):
        raise ValueError("등록 분할 불일치")
    inputs = trusted_json(inputs_path, manifest["inputs_sha256"])
    profiles = trusted_json(profiles_path, manifest["profiles_sha256"])
    if set(inputs) != {"partition", "notices"} or set(profiles) != {"partition", "profiles"}:
        raise ValueError("원문 및 프로필 파일 형식 불일치")
    if inputs["partition"] != mode or profiles["partition"] != mode:
        raise ValueError("원문 또는 프로필의 분할 불일치")
    cases = inputs["notices"]
    family_map = {c["id"]: c["source_family_id"] for c in cases}
    if (
        not cases
        or any(not isinstance(group, str) or not group.strip() for group in family_map.values())
        or len(family_map) != len(cases)
        or manifest["families"] != family_map
        or set(family_map) != set(profiles["profiles"])
    ):
        raise ValueError("등록 공고, 프로필 또는 출처 계열 불일치")
    if mode == "tuning":
        dev = json.loads(INVENTORY.read_bytes())["sets"]["development"][
            "conservative_program_round_groups"
        ]
        declaration = manifest["custodian_family_check"]
        if (
            len(cases) != 20
            or set(dev) & set(family_map)
            or set(dev.values()) & set(family_map.values())
            or set(declaration["disjoint_from"]) != EXPECTED_SPLITS
            or declaration["overlap_count"] != 0
            or not declaration["custodian"].strip()
            or not re.fullmatch("[a-f0-9]{64}", declaration["receipt_sha256"])
        ):
            raise ValueError("튜닝 20건의 보관자 출처 계열 확인이 필요합니다.")
    versions = set()
    content_families = {}
    for case in cases:
        version = (canonical_url(case["url"]), case["body_sha256"])
        if (
            version in versions
            or content_families.setdefault(case["body_sha256"], case["source_family_id"])
            != case["source_family_id"]
        ):
            raise ValueError("중복 공고 판본 또는 같은 본문에 배정된 출처 계열 불일치")
        versions.add(version)
        if set(case) != {
            "id",
            "source_family_id",
            "applicant_group",
            "source",
            "title",
            "body",
            "body_sha256",
            "content_type",
            "attachments",
            "observed_at",
            "as_of",
            "url",
        }:
            raise ValueError("원문 입력의 필드가 등록 형식과 다릅니다.")
        if sha(case["body"].encode()) != case["body_sha256"] or instant(
            case["observed_at"]
        ) > instant(case["as_of"]):
            raise ValueError("공고 판본 또는 관측 시각 불일치")
        if mode == "tuning" and case["source"]["official"] is not True:
            raise ValueError("튜닝 원문의 공식 출처 확인이 필요합니다.")
        receipt = case["source"].get("scan")
        if receipt and (
            receipt["body_sha256"] != case["body_sha256"]
            or receipt["checked_at"] != case["observed_at"]
            or receipt["url"] != case["url"]
        ):
            raise ValueError("원문 판본과 수집 기록 불일치")
        for item in case["attachments"]:
            if instant(item["observed_at"]) > instant(case["as_of"]):
                raise ValueError("평가 시각 이후에 관측한 첨부입니다.")
            if item["status"] == "captured":
                if sha(base64.b64decode(item["bytes_b64"], validate=True)) != item["sha256"]:
                    raise ValueError("첨부 지문 불일치")
            elif (
                item["status"] != "missing"
                or not item.get("reason")
                or item.get("bytes_b64") is not None
            ):
                raise ValueError("첨부 누락 사유 또는 상태 불일치")
        panel = profiles["profiles"][case["id"]]
        if not panel or any(
            set(p) != {"observed_at", "fields"}
            or not isinstance(p["fields"], dict)
            or instant(p["observed_at"]) > instant(case["as_of"])
            for p in panel.values()
        ):
            raise ValueError("프로필 근거 또는 관측 시각 불일치")
        for row in panel.values():
            for fact in row["fields"].get("qualification_records", []):
                if "updated_at" in fact and instant(fact["updated_at"]) > instant(
                    row["observed_at"]
                ):
                    raise ValueError("관측 시점 이후에 바뀐 프로필 근거입니다.")
    return cases, profiles["profiles"]


def _document_summary(detail, attachments):
    missing = sum(item["status"] == "missing" for item in attachments)
    if not detail.document or not detail.parsed or not detail.identity_confirmed:
        return {"review_available": False, "blockers": ["INVALID_EVIDENCE"]}
    try:
        task = document_review_task(
            detail, missing_attachments=missing, attachment_manifest=attachments
        )
    except ChironError as error:
        return {"review_available": False, "blockers": [error.code]}
    return {
        "review_available": task["review_available"],
        "task_sha256": task["task_sha256"],
        "blockers": task["blockers"],
        "segment_count": len(task["segments"]),
    }


def execute(case, panel, mode, policy, *, document_review=False):
    from chiron.research_relations import research_relation_review

    url = case["url"]
    data = case["source"]
    source = Source(
        data["id"],
        data["name"],
        "external",
        "https://" + urlsplit(url).netloc + "/",
        "research-study",
        official=data["official"],
    )
    record = Record(case["id"], url, case["title"], ("scholarship",), url)
    clock = instant(case["as_of"])
    local_day = instant(case["observed_at"]).date()
    detail = extract_detail(
        record,
        case["body"],
        source=source,
        content_type=case["content_type"],
        reference_date=local_day,
        capture_necessity=policy == "scoped_necessity",
    )
    research = research_relation_review(detail, applicant_group=case["applicant_group"])
    record = detail.record
    warnings = list(detail.warnings)
    for attachment in case["attachments"]:
        if attachment["status"] == "missing":
            warnings.append("MISSING_ATTACHMENT")
            continue
        try:
            document = parse_attachment(
                base64.b64decode(attachment["bytes_b64"], validate=True),
                filename=attachment["filename"],
            )
            after = extract_attachment(
                record,
                document,
                url=attachment["url"],
                source=source,
                reference_date=instant(attachment["observed_at"]).date(),
            )
            record = after.record
            warnings.extend(after.warnings)
        except (ChironError, ValueError, OSError) as exc:
            warnings.append(getattr(exc, "code", "ATTACHMENT_PARSE_FAILED"))
    if case["attachments"] or detail.attachments:
        # 관계 검증기는 본문 범위만 확인한다. 첨부까지 합친 전역 식으로 승격하지 않는다.
        research = dict(research, status="NEEDS_VERIFICATION", expression=None, exceptions=[])
        warnings.append("CROSS_DOCUMENT_SCOPE_UNRESOLVED")
    review = (
        _document_summary(replace(detail, record=record), case["attachments"])
        if document_review
        else None
    )
    opportunity = dict(record.storage(), id=record.key)
    receipt = data.get("scan")
    if receipt:
        # 실제 수집 결과가 있는 경우에만 그 판본과 시각으로 임시 DB를 채운다.
        with TemporaryDirectory(prefix="chiron-tuning-") as tmp:
            store = Chiron(Path(tmp)).public
            store.apply(
                [
                    Scan(
                        source,
                        Health(receipt["status"]),
                        receipt["checked_at"],
                        (record,),
                        listing_parsed=receipt["listing_parsed"],
                        failure_code=receipt.get("failure_code"),
                        mode="fixture" if mode == "synthetic" else "live_snapshot",
                    )
                ]
            )
            opportunity = store.get(record.key)
    answers = {
        key: assess_readiness(opportunity, p["fields"], clock=clock, rejection_policy=policy)
        for key, p in panel.items()
    }
    decisions = {key: answer["decision"] for key, answer in answers.items()}
    proofs = {
        key: answer["rejection_proof"]["policy"]
        for key, answer in answers.items()
        if "rejection_proof" in answer
    }
    return {
        **({"document_review": review} if document_review else {}),
        "relation_status": research["status"],
        "applicant_group": research.get("applicant_group"),
        "expression": research["expression"],
        "exceptions": research["exceptions"],
        "decisions": decisions,
        "proof_policies": proofs,
        "relation_blockers": research["blockers"],
        "relation_nodes": research["nodes"] if research["expression"] is not None else [],
        "warnings": sorted(set(warnings)),
    }


def scoped_atoms(node, group):
    if not node:
        return Counter()
    if "kind" in node:
        return (
            Counter({(group, json.dumps(node, sort_keys=True, ensure_ascii=False)): 1})
            if node["kind"] != "unparsed"
            else Counter()
        )
    return sum((scoped_atoms(child, group) for child in node["conditions"]), Counter())


def exception_bindings(rows, tree, group):
    found = Counter()
    for row in rows:
        signature = []
        for key in ("target_path", "exception_path"):
            path = row[key]
            if not re.fullmatch(r"required(?:\.conditions\[\d+\])*", path):
                raise ValueError("예외 연결 경로 형식 오류")
            node = tree

            for index in re.findall(r"\[(\d+)\]", path):
                node = node["conditions"][int(index)]
            signature.append((path, bound_rule(node)))
        found[(group, row["scope"], *signature)] += 1
    return found


def score_case(gold, output):
    desired = gold["expression"]
    predicted = output.get("expression")
    if any(
        tree is not None and (not isinstance(tree, dict) or bound_rule(tree) is None)
        for tree in (desired, predicted)
    ):
        raise ValueError("평가에 등록한 논리식의 형식이 잘못되었습니다.")
    group = gold["applicant_group"]
    observed_group = output.get("applicant_group")
    stats = decision_counts(gold["decisions"], output.get("decisions", {}))
    wanted, actual = scoped_atoms(desired, group), scoped_atoms(predicted, observed_group)
    common = (wanted & actual).total()
    stats.update(
        condition_precision=(common, actual.total()), condition_recall=(common, wanted.total())
    )
    expected = exception_bindings(gold["exceptions"], desired, group)
    received = exception_bindings(output.get("exceptions", []), predicted, observed_group)
    hit = (expected & received).total()
    stats.update(
        exception_precision=(hit, received.total()), exception_recall=(hit, expected.total())
    )
    stats["exact_tree"] = (
        int(
            desired is not None
            and predicted is not None
            and group == observed_group
            and bound_rule(desired) == bound_rule(predicted)
        ),
        int(desired is not None),
    )

    def operators(tree):
        if not tree or "operator" not in tree:
            return set()
        return {tree["operator"]}.union(*(operators(child) for child in tree["conditions"]))

    for operator in ("all", "any", "not"):
        present = operator in operators(desired)
        stats["exact_tree_with_" + operator] = int(present and stats["exact_tree"][0]), int(present)
    stats["unresolved_tree_correct"] = (
        int(
            desired is None
            and output.get("relation_status") == "NEEDS_VERIFICATION"
            and predicted is None
        ),
        int(desired is None),
    )
    return stats


def product_identity():
    def git(*args):
        return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()

    return {
        "commit": git("rev-parse", "HEAD"),
        "source_tree": git("rev-parse", "HEAD:src"),
        "source_dirty": bool(git("status", "--porcelain", "--", "src")),
        "driver_sha256": sha(Path(__file__).read_bytes()),
        "protocol_sha256": sha((ROOT / "docs/READINESS-CONTRACT-DRAFT-2.md").read_bytes()),
        "scorer_sha256": sha(Path(__file__).with_name("research_metrics.py").read_bytes()),
    }


def run(args):
    manifest = trusted_json(args.manifest, args.manifest_sha256)
    cases, profiles = register(manifest, args.inputs, args.profiles, args.partition)
    binding = {
        "partition": args.partition,
        "manifest_sha256": args.manifest_sha256,
        "inputs_sha256": manifest["inputs_sha256"],
        "profiles_sha256": manifest["profiles_sha256"],
    }
    if (
        args.policy not in manifest["policies"]
        or manifest["extraction"] != "chiron.scoped-relations/1"
    ):
        raise ValueError("등록 정책 또는 추출기 불일치")
    if "document_review" in manifest:
        if manifest["document_review"] != DOCUMENT_TASK:
            raise ValueError("등록한 문서 검토 규약이 다릅니다.")
        binding["document_review"] = DOCUMENT_TASK
    binding["policy"] = args.policy
    binding["capture_necessity"] = args.policy == "scoped_necessity"
    binding["extraction"] = manifest["extraction"]
    if args.command == "predict":
        identity = product_identity()
        if args.partition == "tuning" and (
            identity["source_dirty"] or identity != manifest["product"]
        ):
            raise ValueError("튜닝 예측 전에 등록한 깨끗한 제품과 채점기가 필요합니다.")
        records, failures = {}, {}
        for case in cases:
            try:
                records[case["id"]] = execute(
                    case,
                    profiles[case["id"]],
                    args.partition,
                    args.policy,
                    document_review="document_review" in binding,
                )
            except ChironError as error:
                failures[case["id"]] = error.code
        return binding | {
            "schema": "chiron.research-tuning-predictions/1",
            "product": identity,
            "model_calls": 0,
            "failures": failures,
            "records": records,
        }
    pred = trusted_json(args.predictions, args.predictions_sha256)
    if (
        pred["schema"] != "chiron.research-tuning-predictions/1"
        or any(pred.get(k) != v for k, v in binding.items())
        or (
            args.partition == "tuning"
            and (
                pred["product"] != manifest["product"] or product_identity() != manifest["product"]
            )
        )
    ):
        raise ValueError("등록한 예측 파일과 평가 입력 또는 채점기 불일치")
    gold = trusted_json(args.gold, manifest["gold_sha256"])
    if gold["partition"] != args.partition or gold["inputs_sha256"] != manifest["inputs_sha256"]:
        raise ValueError("튜닝 정답의 원문 식별 실패")
    expected = profiles.keys()
    if (
        set(gold["records"]) != expected
        or (pred["records"].keys() | pred["failures"].keys()) - expected
        or pred["records"].keys() & pred["failures"].keys()
    ):
        raise ValueError("등록 범위 밖 공고 또는 정답 누락")
    rows = []
    for key in expected:
        ref = gold["records"][key]
        if ref["decisions"].keys() != profiles[key].keys():
            raise ValueError("정답과 사전 등록 프로필 불일치")
        rows.append(score_case(ref, pred["records"].get(key, {})))
    return binding | {
        "product": pred["product"],
        "gold_sha256": manifest["gold_sha256"],
        "predictions_sha256": args.predictions_sha256,
        "registered_notices": len(expected),
        "missing_notices": len(expected - pred["records"].keys()),
        "metrics": aggregate(rows),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    for name in ("predict", "score"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--partition", choices=["synthetic", "tuning"], required=True)
        for key in ("manifest", "inputs", "profiles", "output"):
            cmd.add_argument("--" + key, type=Path, required=True)
        cmd.add_argument("--manifest-sha256", required=True)
        cmd.add_argument(
            "--policy", choices=["off", "publisher_proof", "scoped_necessity"], default="off"
        )
        if name == "score":
            cmd.add_argument("--predictions", type=Path, required=True)
            cmd.add_argument("--predictions-sha256", required=True)
            cmd.add_argument("--gold", type=Path, required=True)
    opts = cli.parse_args()
    result = run(opts)
    with opts.output.open("x", encoding="utf-8") as out:
        out.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
