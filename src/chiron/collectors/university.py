import csv
from pathlib import Path
from urllib.parse import urlsplit

from ..core import digest, public_url

CATALOG = "https://www.data.go.kr/data/15107736/standard.do"
HEADERS = {"학교명", "홈페이지주소", "본분교구분명", "학교구분명", "시도명"}
FOUR_YEAR_TYPES = {"대학교", "교육대학교", "산업대학교", "기술대학교", "일반대학"}


def candidates(path: Path, *, encoding: str = "utf-8-sig") -> dict:
    with path.open(encoding=encoding, newline="") as handle:
        reader = csv.DictReader(handle)
        if not HEADERS.issubset(reader.fieldnames or []):
            raise ValueError("University CSV does not contain the required official headers")
        member_catalog = {"registry_source", "source_homepage", "status"}.issubset(
            reader.fieldnames or []
        )
        schools = {}
        unconfirmed = []
        for entry in reader:
            name, region = entry["학교명"].strip(), entry["시도명"].strip()
            campus, school_type = entry["본분교구분명"].strip(), entry["학교구분명"].strip()
            if (
                not name
                or (
                    campus not in {"본교", "본교/캠퍼스"}
                    and not (member_catalog and campus == "미확인")
                )
                or school_type not in FOUR_YEAR_TYPES
            ):
                continue
            key = f"uni-{digest(name + ':' + region)[:16]}"
            site = entry["홈페이지주소"].strip()
            if site and "://" not in site:
                site = f"https://{site}"
            row = {
                "id": key,
                "name": name,
                "region": region,
                "type": school_type,
                "registry_source": public_url(entry["registry_source"])
                if member_catalog
                else CATALOG,
                "status": "CANDIDATE",
                "campus": campus,
                "english_name": entry.get("학교 영문명") or entry.get("영문명") or None,
                "enrollment": entry.get("재학생수") or None,
                "checked_at": entry.get("checked_at") or entry.get("데이터기준일자") or None,
                "selection": "listed association member" if member_catalog else "main campus",
                "original_homepage": entry.get("source_homepage") or entry.get("홈페이지주소"),
                "establishment": entry.get("설립형태구분명") or entry.get("설립구분") or None,
            }
            try:
                homepage = public_url(site)
            except ValueError:
                unconfirmed.append(row)
                continue
            schools.setdefault(
                key, row | {"homepage": homepage, "host": urlsplit(homepage).hostname}
            )
    return {
        "candidates": sorted(
            schools.values(), key=lambda school: (school["region"], school["name"])
        ),
        "unconfirmed_homepages": unconfirmed,
        "distinct_candidates": len(schools),
    }
