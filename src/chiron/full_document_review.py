"""Opt-in full-document model review with fail-closed source verification.

The default extraction path only sends labelled excerpts to a model and stops at
``DOCUMENT_STRUCTURE_REQUIRED`` when a list cannot be reconstructed. This module
is a research route for those notices: a model reads the whole notice once and
returns a rule tree whose every leaf cites a verbatim quote. The verifier below
never turns a proposal into a positive decision on its own:

* a leaf counts only when its quote occurs in the stored source text and every
  number in the leaf appears in that quote;
* conditions the engine rejects are replaced by ``unparsed`` (three-valued logic
  makes the result only less decisive, never wrong in the other direction);
* an ``INELIGIBLE`` result needs every failing leaf to be verified, outside an
  ``any`` group, without an exception marker on its line or continuation lines,
  and two independent model runs must agree;
* ``ELIGIBLE`` is withheld unless the caller opts into ``allow_eligible`` and every
  leaf is verified, structured and free of exception markers.

No model is called here. Callers pass stored responses so runs can be replayed
and their fingerprints registered before scoring.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata

from .eligibility import evaluate_rule, validate_rule

SCHEMA = "chiron.full-document-proposal/1"
_MARKERS = re.compile(
    r"(?<![가-힣])단\s*[,，]|단서\s*조항|다만|예외|면제|미적용|적용\s*(?:하지|제외|안)|제외\s*가능"
    r"|도\s*(?:신청|지원)\s*가능|가능함|또는|혹은|이거나"
)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_ITEM = re.compile(r"^\s*(?:#+\s*)?(?:[가-하]\s*[.)]|\d{1,2}\s*[.)]|[①-⑳]|[-•◦○●□■▶ㅇ]\s|\|)")
_CONTINUATION_LINES = 4
# Profile fields without a stated term (e.g. the current school year) cannot be
# compared with a notice written for a different semester, so they never prove
# ineligibility on their own.
_TERMLESS = {"year_in"}


def _squeeze(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", str(text)).split())


def _strip(node: dict) -> dict:
    if "kind" in node:
        return {k: v for k, v in node.items() if k != "quote"}
    return {"operator": node["operator"], "conditions": [_strip(c) for c in node["conditions"]]}


def _leaves(node: dict) -> list[dict]:
    if "kind" in node:
        return [node]
    return [leaf for child in node["conditions"] for leaf in _leaves(child)]


def _unknown(note: str, quote: str = "") -> dict:
    return {"kind": "unparsed", "value": f"[검증기] {note}", "quote": quote}


def sanitize(node) -> dict:
    """Replace leaves or groups the engine rejects with ``unparsed``."""
    if not isinstance(node, dict):
        return _unknown("잘못된 노드")
    if "kind" in node:
        try:
            validate_rule(_strip(node))
            return node
        except Exception:  # noqa: BLE001 - any rejection means "unknown"
            return _unknown("엔진 미지원 조건", node.get("quote", "") or "")
    if node.get("operator") not in ("all", "any", "not") or not node.get("conditions"):
        return _unknown("잘못된 묶음")
    out = {"operator": node["operator"], "conditions": [sanitize(c) for c in node["conditions"]]}
    try:
        validate_rule(_strip(out))
        return out
    except Exception:  # noqa: BLE001
        return _unknown("엔진 미지원 묶음")


def _sources(body: str, title: str, posted_on: str) -> tuple[str, ...]:
    return tuple(_squeeze(text) for text in (body, title, posted_on) if text)


def verify_leaf(leaf: dict, sources: tuple[str, ...]) -> str | None:
    """Return ``None`` when the leaf is bound to the source, else a reason code."""
    quote = leaf.get("quote")
    if not isinstance(quote, str) or len(_squeeze(quote)) < 2:
        return "NO_QUOTE"
    if not any(_squeeze(quote) in text for text in sources):
        return "QUOTE_NOT_IN_SOURCE"
    if leaf["kind"] == "unparsed":
        return None
    values = leaf.get("value")
    numbers = []
    for value in values if isinstance(values, list) else [values]:
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            or isinstance(value, str)
            and _NUMBER.fullmatch(value)
        ):
            numbers.append(float(value))
    quoted = {float(x) for x in _NUMBER.findall(quote)}
    for number in numbers:
        if number in quoted:
            continue
        if leaf["kind"] == "residency_months" and number % 12 == 0 and number / 12 in quoted:
            continue
        return "NUMBER_NOT_IN_QUOTE"
    if leaf["kind"] == "institution_name" and _squeeze(leaf["value"]) not in _squeeze(quote):
        return "INSTITUTION_NOT_IN_QUOTE"
    return None


def _nearby(body: str, quote: str) -> str:
    """The quoted line plus continuation lines up to the next list item."""
    lines = body.splitlines()
    key = _squeeze(quote)[:20]
    found = []
    for index, line in enumerate(lines):
        if key and key in _squeeze(line):
            found.append(line)
            for following in lines[index + 1 : index + 1 + _CONTINUATION_LINES]:
                if not following.strip():
                    continue
                if _ITEM.match(following):
                    break
                found.append(following)
    return "\n".join(found)


def _institution_core(name: str) -> str:
    text = re.sub(r"^(국립|사립|\(재\)|재단법인)", "", _squeeze(name))
    return re.sub(r"(대학교|대학원|대학|캠퍼스)$", "", text)


def _failing(node: dict, profile: dict, under_any: bool = False) -> list[tuple[dict, bool]]:
    result, _ = evaluate_rule(_strip(node), profile)
    if "kind" in node:
        return [(node, under_any)] if result == "unmet" else []
    if node["operator"] == "all":
        return [x for c in node["conditions"] for x in _failing(c, profile, under_any)]
    if node["operator"] == "not":
        return _met(node["conditions"][0], profile, under_any)
    return [x for c in node["conditions"] for x in _failing(c, profile, True)]


def _met(node: dict, profile: dict, under_any: bool) -> list[tuple[dict, bool]]:
    result, _ = evaluate_rule(_strip(node), profile)
    if "kind" in node:
        return [(node, under_any)] if result == "met" else []
    if node["operator"] == "not":
        return _failing(node["conditions"][0], profile, under_any)
    nested = under_any or node["operator"] == "any"
    return [x for c in node["conditions"] for x in _met(c, profile, nested)]


def _decide_one(rule, body, title, posted_on, profile, allow_eligible):
    try:
        validate_rule(_strip(rule))
    except Exception as error:  # noqa: BLE001
        return "NEEDS_VERIFICATION", "INVALID_RULE:" + str(error)[:60]
    sources = _sources(body, title, posted_on)
    result, _ = evaluate_rule(_strip(rule), profile)
    if result == "met":
        if not allow_eligible:
            return "NEEDS_VERIFICATION", "MET_ELIGIBLE_WITHHELD"
        for leaf in _leaves(rule):
            if leaf["kind"] == "unparsed":
                return "NEEDS_VERIFICATION", "MET_WITH_UNPARSED"
            if reason := verify_leaf(leaf, sources):
                return "NEEDS_VERIFICATION", "MET_" + reason
            if _MARKERS.search(_nearby(body, leaf["quote"])):
                return "NEEDS_VERIFICATION", "MET_EXCEPTION_MARKER"
        return "ELIGIBLE", "ALL_LEAVES_VERIFIED"
    if result != "unmet":
        return "NEEDS_VERIFICATION", result.upper()
    failing = _failing(rule, profile)
    if not failing:
        return "NEEDS_VERIFICATION", "NO_FAILING_LEAF"
    for leaf, under_any in failing:
        if reason := verify_leaf(leaf, sources):
            return "NEEDS_VERIFICATION", reason
        if leaf["kind"] == "unparsed":
            return "NEEDS_VERIFICATION", "UNPARSED_FAILURE"
        if leaf["kind"] == "institution_name":
            mine = profile.get("institution")
            if mine and (
                _institution_core(mine) in _squeeze(leaf["value"])
                or _institution_core(leaf["value"]) in _squeeze(mine)
            ):
                return "NEEDS_VERIFICATION", "INSTITUTION_NEAR_MATCH"
            continue
        if leaf["kind"] in _TERMLESS:
            return "NEEDS_VERIFICATION", "TERM_UNBOUND:" + leaf["kind"]
        if not under_any and _MARKERS.search(_nearby(body, leaf["quote"])):
            return "NEEDS_VERIFICATION", "EXCEPTION_MARKER:" + leaf["kind"]
    return "INELIGIBLE", "+".join(sorted({leaf["kind"] for leaf, _ in failing}))


def decide_run(response, *, body, title, posted_on="", profile, allow_eligible=False):
    """Decide one stored model response for one profile."""
    if not isinstance(response, dict) or not isinstance(response.get("rule"), dict):
        return "NEEDS_VERIFICATION", "NO_RULE"
    raw = response["rule"]
    whole = sanitize(raw)
    if whole.get("kind") != "unparsed":
        parts = [whole]
    else:
        # A top-level AND may exceed engine limits as a whole; each conjunct alone
        # can still prove ineligibility because all of them are required.
        parts = (
            [sanitize(c) for c in raw["conditions"]] if raw.get("operator") == "all" else [whole]
        )
    best = None
    for part in parts:
        decision = _decide_one(part, body, title, posted_on, profile, allow_eligible)
        if decision[0] == "INELIGIBLE":
            return decision
        if decision[0] == "ELIGIBLE" and len(parts) == 1:
            return decision
        best = best or decision
    return best or ("NEEDS_VERIFICATION", "NONE")


def decide(responses, *, body, title, posted_on="", profile, allow_eligible=False):
    """Combine independent runs; a definite answer needs all runs to agree."""
    runs = [
        decide_run(
            r,
            body=body,
            title=title,
            posted_on=posted_on,
            profile=profile,
            allow_eligible=allow_eligible,
        )
        for r in responses
    ]
    labels = {label for label, _ in runs}
    if len(runs) >= 2 and len(labels) == 1 and labels <= {"INELIGIBLE", "ELIGIBLE"}:
        return runs[0][0], runs
    return "NEEDS_VERIFICATION", runs


def fingerprint(responses) -> str:
    raw = json.dumps(responses, ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()
