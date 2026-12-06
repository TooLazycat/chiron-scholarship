"""승인된 튜닝 v2 본문만 사용해 자격 문단 인용과 검토 경로를 대조한다."""

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from statistics import mean
from urllib.parse import urlsplit

BASELINE = "00b2822cbf606b69bf26512d8897e0136d76e9c3"
INPUTS = "3ddb10566114c57be991c7cf4757fea4cabbda660ef4a65bdf8ccf44c3283cd6"
LOCATOR = re.compile(r"text line ([1-9]\d*)(?:, block \d+, chars (\d+):(\d+))?")
MISSING = {"ATTACHMENT_REVIEW_REQUIRED", "ATTACHMENT_UNVERIFIED", "MISSING_ATTACHMENT"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path, checksum):
    raw = path.read_bytes()
    if sha(raw) != checksum:
        raise ValueError("등록한 파일 지문 불일치")
    return json.loads(raw)


def checkout(repo, commit):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

    if git("rev-parse", "HEAD") != commit or git("status", "--porcelain"):
        raise ValueError("등록한 제품의 깨끗한 체크아웃이 필요합니다.")
    return git("rev-parse", "HEAD^{tree}")


def cited_line(lines, cite):
    found = LOCATOR.fullmatch(cite["locator"])
    if not found or not cite["quote"] or int(found[1]) > len(lines):
        return None
    n = int(found[1])
    line = lines[n - 1]
    if found[2] is None:
        return n if " ".join(line.split()) == " ".join(cite["quote"].split()) else None
    start, end = int(found[2]), int(found[3])
    return n if start < end <= len(line) and line[start:end] == cite["quote"] else None


def recover_lines(lines, cite):
    """Match one complete, contiguous normalized quote when legacy rows were folded."""
    match = re.fullmatch(r"text line ([1-9]\d*)(?: \[quote line ([1-9]\d*)\])?", cite["locator"])
    if not match or not cite["quote"].strip():
        return []
    normalized = [" ".join(row.split()) for row in lines]
    expected = " ".join(cite["quote"].split())
    first = int(match[1]) - 1
    starts = range(first, len(lines)) if int(match[2] or "1") > 1 else (first,)
    result = []
    for start in starts:
        if (
            start >= len(lines)
            or not normalized[start]
            or not expected.startswith(normalized[start])
        ):
            continue
        group, pieces = [], []
        for n in range(start, len(lines)):
            if not normalized[n]:
                continue
            pieces.append(normalized[n])
            group.append(n + 1)
            text = " ".join(pieces)
            if text == expected:
                if result:
                    return []
                result = group
                break
            if not expected.startswith(text + " "):
                break
    return result


def predict_one(case, mode, alignment):
    from chiron.collectors.extraction import extract_detail
    from chiron.core import ChironError, Record, Source
    from chiron.hybrid_extraction import extraction_task

    url, meta = case["url"], case["source"]
    source = Source(
        meta["id"],
        meta["name"],
        "external",
        "https://" + urlsplit(url).netloc + "/",
        "research-study",
        official=meta["official"],
    )
    record = Record(case["id"], url, case["title"], ("scholarship",), url)
    detail = extract_detail(
        record,
        case["body"],
        source=source,
        content_type=case["content_type"],
        reference_date=datetime.fromisoformat(case["observed_at"]).date(),
    )
    missing = sum(a["status"] == "missing" for a in case["attachments"])
    if mode == "baseline":
        task = extraction_task(
            dict(detail.record.storage(), id=detail.record.key), include_schema=False
        )
        ready = task["supplement_requested"]
        target = "required"
    else:
        from chiron.research_extraction import document_review_task

        try:
            task = document_review_task(detail, missing_attachments=missing)
            if (
                task["source_sha256"] != case["body_sha256"]
                or task["notice_id"] != record.key
                or task["source_url_sha256"] != sha(url.encode())
                or task["status"] != "PARTIAL"
                or task["requirements_complete"] is not False
            ):
                raise ValueError("원문 판본 또는 검토 상태가 일치하지 않습니다.")
        except ChironError as error:
            if error.code != "INVALID_EVIDENCE":
                raise
            task = {"segments": [], "blockers": [error.code], "review_available": False}
        ready = task["review_available"]
        target = "qualification"
    blockers = set(task["blockers"])
    selected, cited = set(), set()
    invalid = recovered = 0
    lines = case["body"].splitlines()
    for fragment in task["segments"]:
        if mode == "baseline" and fragment["content_sha256"] != case["body_sha256"]:
            raise ValueError("기존 인용의 원문 지문 불일치")
        for quote in [fragment] if mode == "baseline" else fragment["citations"]:
            n = cited_line(lines, quote)
            rows = [n] if n is not None else []
            if not rows and mode == "baseline" and alignment == "contiguous":
                rows = recover_lines(lines, quote)
                recovered += bool(rows)
            if not rows:
                invalid += 1
                continue
            cited.update(rows)
            if fragment["role"] == target:
                selected.update(rows)
    return {
        "id": case["id"],
        "body_sha256": case["body_sha256"],
        "selected": sorted(selected),
        "cited": sorted(cited),
        "invalid": invalid,
        "recovered": recovered,
        "review": ready,
        "blocked_list": not ready and "LIST_STRUCTURE_UNRESOLVED" in blockers,
        "missing": missing,
        "attachment_warning": bool(blockers & MISSING),
        "blockers": sorted(blockers),
    }


def predict(args):
    if args.mode == "baseline" and args.commit != BASELINE:
        raise ValueError("기준 커밋이 다릅니다.")
    tree = checkout(args.repo, args.commit)
    packet = read(args.inputs, INPUTS)
    cases = packet["notices"]
    if packet["partition"] != "tuning" or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("튜닝 분할을 확인하세요.")
    if len(cases) != 20 or any(sha(c["body"].encode()) != c["body_sha256"] for c in cases):
        raise ValueError("공고 수 또는 원문 지문 불일치")
    sys.path.insert(0, str(args.repo.resolve() / "src"))
    start = time.perf_counter()
    records = [predict_one(c, args.mode, args.alignment) for c in cases]
    print(f"seconds={time.perf_counter() - start:.4f}")
    checkout(args.repo, args.commit)
    return {
        "schema": "chiron.tuning-section-predictions/1",
        "inputs_sha256": INPUTS,
        "mode": args.mode,
        "alignment": args.alignment,
        "commit": args.commit,
        "tree": tree,
        "model_calls": 0,
        "notices": records,
    }


def ratio(n, d):
    return {"n": n, "d": d, "rate": round(n / d, 4) if d else None}


def wilson(n, d, z=1.959963984540054):
    center = n + z * z / 2
    half = z * math.sqrt(n * (d - n) / d + z * z / 4)
    return [round((center + sign * half) / (d + z * z), 4) for sign in (-1, 1)]


def score_case(ref, row):
    allowed = {n for start, end in ref["ranges"] for n in range(start, end + 1)}
    anchor = ref["anchor"]
    if ref["body_sha256"] != row["body_sha256"] or anchor not in allowed:
        raise ValueError("대조용 기준 행 또는 본문 지문 불일치")
    selected = set(row["selected"])
    if ref["section_heading"] != anchor:
        selected.discard(ref["section_heading"])
    context = set(ref["context_lines"])
    return {
        "id": row["id"],
        "layout": ref["layout"],
        "found": bool(selected & allowed),
        "anchor": anchor in selected,
        "anchor_ready": anchor in selected and row["review"],
        "inside": len(selected & allowed),
        "outside": len(selected - allowed),
        "context": len(context),
        "covered": len(context & set(row["cited"])),
        "review": row["review"],
        "invalid": row["invalid"],
        "recovered": row["recovered"],
        "blocked_list": row["blocked_list"],
        "missing": row["missing"],
        "attachment_warning": row["attachment_warning"],
    }


def score(args):
    pred = read(args.predictions, args.predictions_sha256)
    ref = read(args.reference, args.reference_sha256)
    if (
        pred["inputs_sha256"] != INPUTS
        or ref["inputs_sha256"] != INPUTS
        or pred["schema"] != "chiron.tuning-section-predictions/1"
        or ref["schema"] != "chiron.tuning-section-reference/1"
    ):
        raise ValueError("평가 판본 불일치")
    rows = {r["id"]: r for r in pred["notices"]}
    keys = {r["id"] for r in ref["notices"]}
    if (
        len(rows) != 20
        or len(pred["notices"]) != 20
        or len(ref["notices"]) != 20
        or keys != rows.keys()
    ):
        raise ValueError("누락 또는 중복 공고가 있어 점수를 확정할 수 없습니다.")
    pairs = [score_case(r, rows[r["id"]]) for r in ref["notices"]]

    def total(key):
        return sum(p[key] for p in pairs)

    selected = [p for p in pairs if p["inside"] + p["outside"]]
    context = [p for p in pairs if p["context"]]
    lists = [p for p in context if p["layout"] == "list"]
    missing = [p for p in pairs if p["missing"]]

    def complete(group):
        return ratio(sum(p["anchor"] and p["context"] == p["covered"] for p in group), len(group))

    metrics = {
        k: ratio(total(k), len(pairs))
        for k in ("anchor", "found", "anchor_ready", "review", "blocked_list")
    }
    precision = [p["inside"] / (p["inside"] + p["outside"]) for p in selected]
    metrics.update(
        anchor_wilson95=wilson(total("anchor"), len(pairs)),
        selected_notices=len(selected),
        notice_precision=ratio(total("found"), len(selected)),
        body_line_precision=ratio(total("inside"), total("inside") + total("outside")),
        macro_line_precision=round(mean(precision), 4) if precision else None,
        extra_lines=total("outside"),
        notices_with_extra=sum(p["outside"] > 0 for p in pairs),
        context_lines=ratio(total("covered"), total("context")),
        anchor_with_context=complete(context),
        list_anchor_with_context=complete(lists),
        missing_attachment_warnings=ratio(
            sum(p["attachment_warning"] for p in missing), len(missing)
        ),
        invalid_citations=total("invalid"),
        recovered_citations=total("recovered"),
    )
    return {
        "schema": "chiron.tuning-section-score/1",
        "reference_sha256": args.reference_sha256,
        "predictions_sha256": args.predictions_sha256,
        "metrics": metrics,
        "notices": pairs,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="operation", required=True)
    pred = sub.add_parser("predict")
    pred.add_argument("--repo", type=Path, required=True)
    pred.add_argument("--mode", choices=("baseline", "candidate"), required=True)
    pred.add_argument("--commit", required=True)
    pred.add_argument("--alignment", choices=("direct", "contiguous"), default="contiguous")
    pred.add_argument("--inputs", type=Path, required=True)
    score_cli = sub.add_parser("score")
    for name in ("reference", "predictions"):
        score_cli.add_argument("--" + name, type=Path, required=True)
        score_cli.add_argument("--" + name + "-sha256", required=True)
    for cmd in (pred, score_cli):
        cmd.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    result = predict(args) if args.operation == "predict" else score(args)
    result["runner_sha256"] = sha(Path(__file__).read_bytes())
    result["protocol_sha256"] = sha(Path(__file__).with_name("protocol.md").read_bytes())
    blob = (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode()
    with args.output.open("xb") as dest:
        dest.write(blob)
    print(sha(blob))
