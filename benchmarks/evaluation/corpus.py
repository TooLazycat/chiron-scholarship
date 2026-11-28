"""Read immutable holdout specimens and their separate field-level reference values."""

import csv
import hashlib
import html
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent
CATALOG_URL = "https://thechoa.chosun.ac.kr/clientMain/a/t/getAllNcrListAjax.do"
PANELS = ["initial", "confirmation", "fieldwork"]
HASHES = {
    "../fieldwork/deadline_labels.json": "fb91df26e64937dac886e0359cafe589f5bebbba48261c4c7f22f3bf83da3723",
    "confirmation_fragments.jsonl": "f6f0af8168cce720caaae38323385dcfe7071ece1b6882b21793cfd5ae1cf71d",
    "confirmation_labels.jsonl": "36cbac9c87597de4e69ccde9c23325ad76643df2524ee767809d55173d4840b2",
    "chosun_program_cards.csv": "a9e8f2ccd4c4a188275d28a21e04908719c37658ed98099dd61a5b4879f4070f",
    "deadline_labels.jsonl": "c453517e57e291a193b34ea79f807d31083e0e57607f58923372e43d68dbf9a1",
    "notice_fragments.jsonl": "fce76cf6e513fb0fbd2da71cfd6109b12b1ad33724b4d20720f95eac7dfc1a93",
}


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def check_inputs() -> None:
    for filename, expected_hash in HASHES.items():
        data = (DIRECTORY / filename).read_bytes()
        # Cross-platform checkouts may change line endings; content is frozen at UTF-8/LF.
        if sha256(data.replace(b"\r\n", b"\n")) != expected_hash:
            raise ValueError(f"Holdout input changed: {filename}")


@dataclass(frozen=True)
class Specimen:
    id: str
    stratum: str
    origin: str
    url: str
    display_title: str
    passages: tuple[str, ...]
    published_on: date | None = None

    @property
    def markup(self) -> str:
        lines = [f"<h1>{html.escape(self.display_title)}</h1>"]
        lines.extend(f"<p>{html.escape(line)}</p>" for line in self.passages)
        return "<article>\n" + "\n".join(lines) + "\n</article>"


def jsonlines(filename: str):
    with (DIRECTORY / filename).open(encoding="utf-8") as file:
        for line in file:
            yield json.loads(line)


def catalog_rows():
    with (DIRECTORY / "chosun_program_cards.csv").open(encoding="utf-8", newline="") as file:
        yield from csv.DictReader(file)


def school_fieldwork():
    return json.loads(
        (DIRECTORY.parent / "fieldwork/deadline_labels.json").read_text(encoding="utf-8")
    )["cases"]


def specimens(panel: str = "initial") -> list[Specimen]:
    check_inputs()
    if panel not in PANELS:
        raise ValueError("Unknown evaluation panel")
    if panel == "fieldwork":
        return [
            Specimen(
                row["case_id"],
                "independent_school_fieldwork",
                "web_excerpt",
                row["source_url"],
                row["title"],
                (row["evidence"],),
                date.fromisoformat(row["published_on"]),
            )
            for row in school_fieldwork()
        ]
    confirmation = panel == "confirmation"
    entries = [
        Specimen(
            item["id"],
            "unseen_confirmation_fragments" if confirmation else "varied_source_fragments",
            item["origin"],
            item["source_url"],
            item["title"],
            tuple(item["passages"]),
        )
        for item in jsonlines(
            "confirmation_fragments.jsonl" if confirmation else "notice_fragments.jsonl"
        )
    ]
    if confirmation:
        return entries
    for row in catalog_rows():
        catalog_id = f"chosun-{row['application_line']}"
        # Do not redistribute the university's program names or HTML. The row is the unit,
        # not a fetched detail page. Compare the role of two factual date ranges in this card.
        periods = [
            f"{label} {row[key + '_start'].replace('-', '.')} ~ {row[key + '_end'].replace('-', '.')}"
            for label, key in (("신청기간", "application"), ("운영기간", "operation"))
        ]
        entries.append(
            Specimen(
                catalog_id,
                "one_catalog_template",
                "card",
                CATALOG_URL,
                f"비교과 표본 {row['application_line']}",
                tuple(periods),
            )
        )
    return entries


def reference(panel: str = "initial") -> dict:
    if panel not in PANELS:
        raise ValueError("Unknown evaluation panel")
    if panel == "fieldwork":
        return {
            row["case_id"]: {
                "kind": "datetime" if row["expected_kind"] == "minute" else row["expected_kind"],
                "expected": row["expected_value"],
            }
            for row in school_fieldwork()
        }
    if panel == "confirmation":
        return {row["id"]: row for row in jsonlines("confirmation_labels.jsonl")}
    rows = {row["id"]: row for row in jsonlines("deadline_labels.jsonl")}
    for row in catalog_rows():
        rows[f"chosun-{row['application_line']}"] = {
            "kind": "date",
            "expected": row["application_end"],
        }
    return rows


def date_key(value, precision):
    if not value:
        return None
    if precision == "date":
        parsed = date.fromisoformat(value)
        return ("date", parsed)
    if precision == "datetime":
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is None:
            raise ValueError(f"Naive predicted deadline: {value}")
        return ("datetime", moment)
    raise ValueError(f"Unsupported precision: {precision}")


def ratio(numerator: int, denominator: int) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "percent": round(100 * numerator / denominator, 2) if denominator else None,
    }


def score(predictions: dict, references: dict) -> tuple[dict, dict]:
    if predictions.keys() != references.keys():
        raise ValueError("Prediction and reference IDs differ")
    values = {
        "applicable": 0,
        "provided": 0,
        "correct": 0,
        "nonfixed": 0,
        "false": 0,
        "all_provided": 0,
        "trace": 0,
        "correct_trace": 0,
    }
    reasons = {}
    for row_id, gold in references.items():
        pred = predictions[row_id]
        supplied = bool(pred["value"]) and pred.get("status") not in {"CONFLICT", "UNVERIFIED"}
        fixed = gold["kind"] in {"date", "datetime"}
        correct = (
            supplied
            and fixed
            and date_key(pred["value"], pred["precision"])
            == date_key(gold["expected"], gold["kind"])
        )
        traceable = supplied and bool(pred.get("quote_matches_input"))
        values["applicable"] += int(fixed)
        values["provided"] += int(supplied and fixed)
        values["correct"] += int(correct)
        values["nonfixed"] += int(not fixed)
        values["false"] += int(supplied and not fixed)
        values["all_provided"] += int(supplied)
        values["trace"] += int(traceable)
        values["correct_trace"] += int(correct and traceable)
        if not fixed and supplied:
            reasons[row_id] = "single_deadline_for_nonfixed"
        elif fixed and not supplied:
            reasons[row_id] = "withheld"
        elif fixed and not correct:
            reasons[row_id] = "wrong_value_or_precision"
    return {
        "specimens": len(references),
        "correct_among_supplied_for_applicable": ratio(values["correct"], values["provided"]),
        "provided_among_applicable": ratio(values["provided"], values["applicable"]),
        "correct_among_all_applicable": ratio(values["correct"], values["applicable"]),
        "incorrect_single_on_nonfixed": ratio(values["false"], values["nonfixed"]),
        "correct_among_all_single_deadline_claims": ratio(
            values["correct"], values["all_provided"]
        ),
        "quote_matched_in_replay_input": ratio(values["trace"], values["all_provided"]),
        "correct_and_quote_matched_among_applicable": ratio(
            values["correct_trace"], values["applicable"]
        ),
    }, reasons
