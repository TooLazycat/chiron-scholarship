"""Aggregate held tuning predictions without promoting local leaves to a rule."""

if __package__:
    from .research_tuning import aggregate, scoped_atoms, score_case
else:
    from research_tuning import aggregate, scoped_atoms, score_case


def _local_counts(expected, output):
    # Keep all registered occurrences. A leaf without a path can earn only one match.
    wanted = scoped_atoms(expected["expression"], expected["applicant_group"])
    proposed = set()
    for atom in output.get("atoms", []):
        if (
            not isinstance(atom, dict)
            or "kind" not in atom
            or {"conditions", "operator"} & atom.keys()
        ):
            raise ValueError("국소 조건에는 단일 항목만 허용합니다.")
        proposed.update(scoped_atoms(atom, output.get("applicant_group")))
    hits = len(proposed.intersection(wanted))
    return {
        "local_atom_precision": (hits, len(proposed)),
        "local_atom_recall": (hits, wanted.total()),
    }


def _line_counts(ref, output):
    allowed = {n for start, end in ref["ranges"] for n in range(start, end + 1)}
    anchor = ref["anchor"]
    lines = output.get("selected", [])
    if anchor not in allowed or any(type(n) is not int or n < 1 for n in lines):
        raise ValueError("자격 근거의 원문 행 번호를 확인하세요.")
    selected = set(lines)
    if ref["section_heading"] != anchor:
        selected.discard(ref["section_heading"])
    return {
        "evidence_line_precision": (len(selected & allowed), len(selected)),
        "outside_lines": (len(selected - allowed), len(selected)),
        "anchor_recall": (int(anchor in selected), 1),
    }


def score(gold, predictions, reference):
    """Return only aggregates. Missing outputs retain all registered recall denominators."""
    if (
        gold.get("partition") != "tuning"
        or reference.get("schema") != "chiron.tuning-section-reference/1"
        or not gold.get("inputs_sha256")
        or gold["inputs_sha256"] != reference["inputs_sha256"]
    ):
        raise ValueError("튜닝 자료와 자격 행 주석의 판본을 확인하세요.")
    refs = {row["id"]: row for row in reference["notices"]}
    records = gold["records"]
    if (
        not records
        or refs.keys() != records.keys()
        or len(refs) != len(reference["notices"])
        or predictions.keys() - records.keys()
    ):
        raise ValueError("등록 공고와 예측 또는 주석의 범위가 다릅니다.")
    rows = []
    for key, expected in records.items():
        output = predictions.get(key, {})
        stats = score_case(expected, output)
        stats.update(_local_counts(expected, output))
        stats.update(_line_counts(refs[key], output))
        rows.append(stats)
    return {
        "metrics": aggregate(rows),
        "registered_notices": len(records),
        "missing_notices": len(records.keys() - predictions.keys()),
    }
