"""LLM 전체 추출 + 원문 검증기 판정기 (실험, 엔진 main 미변경).

입력: 평가 입력 JSON(cases, synthetic_profiles), 두 실행의 응답 폴더(response-NN.json, 과제 순서 = cases 순서).
판정: '지원 가능'은 절대 내지 않는다. '지원 불가'는 두 실행 모두 아래 검증을 통과한 실패 조건으로 불충족일 때만.
엔진 평가기 chiron.eligibility.evaluate_rule만 호출한다.
"""
import json, re, sys, glob, os
sys.path.insert(0, "/home/user/chiron-main/src")
from chiron.eligibility import evaluate_rule, validate_rule

META = {}
POLICY = {
    "exception_window": 2,  # 실패 조건 인용 줄 앞뒤 몇 줄을 예외 표지 검사할지
}
# 예외·대안 표지: 실패 조건 근처에 있는데 트리에서 그 조건이 any 아래에 없으면 보류
MARKERS = re.compile(r"(?<![가-힣])단\s*[,，]|단서\s*조항|다만|예외|면제|미적용|적용\s*(?:하지|제외|안)|제외\s*가능|도\s*(?:신청|지원)\s*가능|가능함|또는|혹은|이거나")
NUM = re.compile(r"\d+(?:\.\d+)?")


def sq(s):
    return "".join(str(s).split())


def strip(node):
    if "kind" in node:
        return {k: v for k, v in node.items() if k != "quote"}
    return {"operator": node["operator"], "conditions": [strip(c) for c in node["conditions"]]}


def leaf_ok(leaf, body, title):
    """인용이 원문에 글자 그대로 있고, 조건의 숫자가 인용에 보인다."""
    q = leaf.get("quote")
    if not isinstance(q, str) or len(sq(q)) < 2:
        return False, "no-quote"
    if sq(q) not in sq(body) and sq(q) not in sq(title) and sq(q) not in sq(META.get("posted_on", "")):
        return False, "quote-not-in-body"
    if leaf["kind"] == "unparsed":
        return True, ""
    vals = leaf.get("value")
    nums = []
    for v in (vals if isinstance(vals, list) else [vals]):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            nums.append(v)
        elif isinstance(v, str) and NUM.fullmatch(v):
            nums.append(v)
    qn = {float(x) for x in NUM.findall(q)}
    for n in nums:
        if float(n) not in qn:
            if leaf["kind"] == "residency_months" and float(n) % 12 == 0 and float(n) / 12 in qn:
                continue
            return False, "number-not-in-quote"
    if leaf["kind"] == "institution_name" and sq(leaf["value"]) not in sq(q):
        return False, "inst-not-in-quote"
    return True, ""


ITEM = re.compile(r"^\s*(?:#+\s*)?(?:[가-하]\s*[.)]|\d{1,2}\s*[.)]|[①-⑳]|[-•◦○●□■▶ㅇ]\s|\|)")


def lines_near(body, quote, w):
    """인용이 있는 줄과, 그 뒤에 이어지는 보충 줄(※, *, 괄호, '단'으로 시작하거나 목록 기호가 없는 줄)만 본다.
    다음 목록 항목(가./1)/-/표 행)이 나오면 멈춘다. 앞 줄은 보지 않는다(제목 줄의 '또는' 등 오탐 방지)."""
    ls = body.splitlines()
    out = []
    key = sq(quote)[:20]
    for i, l in enumerate(ls):
        if key and key in sq(l):
            out.append(l)
            for nxt in ls[i + 1: i + 1 + w + 2]:
                if not nxt.strip():
                    continue
                if ITEM.match(nxt):
                    break
                out.append(nxt)
    return "\n".join(out)


def inst_core(s):
    s = re.sub(r"^(국립|사립|\(재\)|재단법인)", "", sq(s))
    return re.sub(r"(대학교|대학원|대학|캠퍼스)$", "", s)


def failing_leaves(node, profile, under_any=False):
    """불충족에 책임이 있는 리프(all 아래 unmet 자식, not 아래 met 자식)를 모은다. any 아래면 표시."""
    r, _ = evaluate_rule(strip(node), profile)
    if "kind" in node:
        return [(node, under_any)] if r == "unmet" else []
    op = node["operator"]
    if op == "all":
        return [x for c in node["conditions"] for x in failing_leaves(c, profile, under_any)]
    if op == "not":
        c = node["conditions"][0]
        # not(X)가 unmet = X가 met. X 안에서 met인 리프가 책임
        return met_leaves(c, profile, under_any)
    # any: 모든 자식이 unmet일 때만 unmet
    return [x for c in node["conditions"] for x in failing_leaves(c, profile, True)]


def met_leaves(node, profile, under_any):
    r, _ = evaluate_rule(strip(node), profile)
    if "kind" in node:
        return [(node, under_any)] if r == "met" else []
    if node["operator"] == "not":
        return failing_leaves(node["conditions"][0], profile, under_any)
    return [x for c in node["conditions"] for x in met_leaves(c, profile, under_any or node["operator"] == "any")]


def all_leaves(node):
    if "kind" in node:
        return [node]
    return [x for c in node["conditions"] for x in all_leaves(c)]


def sanitize(node):
    """엔진이 받지 않는 조건·묶음(크기 초과 등)은 '모름'(unparsed)으로 바꾼다. 3값 논리에서 모름으로 바꾸면
    판정이 덜 확정적으로만 바뀌므로 틀린 확정을 만들지 않는다."""
    if "kind" in node:
        try:
            validate_rule(strip(node)); return node
        except Exception:
            return {"kind": "unparsed", "value": "[검증기] 엔진 미지원 조건", "quote": node.get("quote", "")}
    if node.get("operator") not in ("all", "any", "not") or not node.get("conditions"):
        return {"kind": "unparsed", "value": "[검증기] 잘못된 묶음", "quote": ""}
    out = {"operator": node["operator"], "conditions": [sanitize(c) for c in node["conditions"]]}
    try:
        validate_rule(strip(out)); return out
    except Exception:
        return {"kind": "unparsed", "value": "[검증기] 엔진 미지원 묶음", "quote": ""}


def top_split(rule):
    """최상위 all이 엔진 크기 제한에 걸리면 자식별로 나눠 판정한다(all이므로 하나라도 불충족이면 전체 불충족)."""
    return rule["conditions"] if rule.get("operator") == "all" else [rule]


def run_decision(resp, case, profile):
    if not resp or not isinstance(resp.get("rule"), dict):
        return "NEEDS_VERIFICATION", "no-rule"
    raw = resp["rule"]
    parts = [sanitize(c) for c in top_split(raw)]
    whole = sanitize(raw)
    if "kind" not in whole or whole["kind"] != "unparsed":
        parts = [whole]
    best = ("NEEDS_VERIFICATION", "none")
    for part in parts:
        d, why = run_decision_one(part, case, profile)
        if d == "INELIGIBLE":
            return d, why
        if d == "ELIGIBLE" and len(parts) == 1:
            return d, why
        best = (d, why) if best[1] == "none" else best
    return best


def run_decision_one(rule, case, profile):
    """한 실행(또는 최상위 all의 한 자식)의 판정과 사유."""
    try:
        validate_rule(strip(rule))
    except Exception as e:
        return "NEEDS_VERIFICATION", "invalid:" + str(e)[:60]
    r, _ = evaluate_rule(strip(rule), profile)
    if r == "met" and STAGE2:
        return eligible_check(rule, case)
    if r != "unmet":
        return "NEEDS_VERIFICATION", r
    fails = failing_leaves(rule, profile)
    if not fails:
        return "NEEDS_VERIFICATION", "no-fail-leaf"
    body, title = case["body"], case["title"]
    for leaf, under_any in fails:
        ok, why = leaf_ok(leaf, body, title)
        if not ok:
            return "NEEDS_VERIFICATION", why
        if leaf["kind"] == "unparsed":
            return "NEEDS_VERIFICATION", "unparsed-fail"
        if leaf["kind"] == "institution_name":
            pi = profile.get("institution")
            if pi and (inst_core(pi) in sq(leaf["value"]) or inst_core(leaf["value"]) in sq(pi)):
                return "NEEDS_VERIFICATION", "inst-near-match"
        if leaf["kind"] != "institution_name" and not under_any and MARKERS.search(lines_near(body, leaf["quote"], POLICY["exception_window"]) or ""):
            return "NEEDS_VERIFICATION", "exception-marker:" + leaf["kind"]
    return "INELIGIBLE", "+".join(sorted({l["kind"] for l, _ in fails}))


STAGE2 = os.environ.get("FULLX_STAGE2") == "1"


def eligible_check(rule, case):
    """2단계(제안): 모든 리프가 정형·검증 통과, unparsed 없음, 어느 리프 근처에도 예외 표지 없음일 때만 지원 가능."""
    body, title = case["body"], case["title"]
    for leaf in all_leaves(rule):
        if leaf["kind"] == "unparsed":
            return "NEEDS_VERIFICATION", "met-but-unparsed"
        ok, why = leaf_ok(leaf, body, title)
        if not ok:
            return "NEEDS_VERIFICATION", "met-but-" + why
        if MARKERS.search(lines_near(body, leaf["quote"], POLICY["exception_window"]) or ""):
            return "NEEDS_VERIFICATION", "met-but-marker"
    return "ELIGIBLE", "all-verified"


def load_run(d, n):
    out = []
    for i in range(1, n + 1):
        p = f"{d}/response-{i:02d}.json"
        try:
            out.append(json.load(open(p)))
        except Exception:
            out.append(None)
    return out


def predict(inputs, dirA, dirB):
    cases, profiles = inputs["cases"], inputs["synthetic_profiles"]
    A, B = load_run(dirA, len(cases)), load_run(dirB, len(cases))
    pred, why = {}, {}
    from registry import lookup
    for c, a, b in zip(cases, A, B):
        r = lookup(c["official_url"]); META["posted_on"] = f"{r[0]}: {r[1]}" if r else ""
        for x in (a, b):
            if x and x.get("notice_id") not in (None, c["id"]):
                raise ValueError(("order mismatch", c["id"], x.get("notice_id")))
        pred[c["id"]], why[c["id"]] = {}, {}
        for n, p in profiles.items():
            da, ra = run_decision(a, c, p)
            db, rb = run_decision(b, c, p)
            d = da if da == db and da in ("INELIGIBLE", "ELIGIBLE") else "NEEDS_VERIFICATION"
            pred[c["id"]][n] = d
            why[c["id"]][n] = (da, ra, db, rb)
    return pred, why


def score(pred, gold):
    from collections import Counter
    g = {c["id"]: c["decisions"] for c in gold["cases"]}
    conf = Counter((g[k][n], d) for k, r in pred.items() for n, d in r.items())
    tot = sum(conf.values()); acc = sum(v for (a, b), v in conf.items() if a == b)
    fi = sum(v for (a, b), v in conf.items() if b == "INELIGIBLE" and a != "INELIGIBLE")
    fe = sum(v for (a, b), v in conf.items() if b == "ELIGIBLE" and a != "ELIGIBLE")
    return {"accuracy": f"{acc}/{tot} ({acc/tot:.1%})", "false_ineligible": fi, "false_eligible": fe,
            "confusion": {f"{a}->{b}": v for (a, b), v in sorted(conf.items())}}


if __name__ == "__main__":
    inp, gold, A, B = sys.argv[1:5]
    pred, why = predict(json.load(open(inp)), A, B)
    print(json.dumps(score(pred, json.load(open(gold))), ensure_ascii=False))
    if len(sys.argv) > 5:
        json.dump({"pred": pred, "why": why}, open(sys.argv[5], "w"), ensure_ascii=False, indent=1)
