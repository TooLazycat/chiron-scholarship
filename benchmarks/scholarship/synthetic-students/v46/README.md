# v4.6 (2026-12-07, tuning sets only)

Profile-answerable items are no longer asked per notice (prompt v5 and stage-3 rules unchanged from v4.5):
- `catalog._profile_fact`: "외국인 교환학생" -> not KR citizenship (+ exchange status asked), "외국인 유학생" -> not KR,
  "수료생/수료자" -> enrollment == completed, "F/N 과목 없음/있음" -> f_grade.
- `judge`: citizenship is an optional fact (sensitive field in main); undeclared citizenship stays unknown and is asked.
- `predict`: a verified school year without a reference term decides only when the student's current year and the next
  year give the same answer (ineligibility still never rests on a termless year); an empty institution is plain
  INELIGIBLE, not INSTITUTION_NEAR_MATCH.

Tuning-set results (no final set scored yet): eval-v4 dev 288/306, val 274/279, tuning-v2 879/1000; false ELIGIBLE 0
and false INELIGIBLE 0 on all three. Only the empty-institution rule fired on dev/val (17 pairs NV -> INELIGIBLE);
the other rules need a new final set to be measured.
