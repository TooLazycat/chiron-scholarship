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
        schools = {}
        unconfirmed = []
        for entry in reader:
            name, region = entry["학교명"].strip(), entry["시도명"].strip()
            campus, school_type = entry["본분교구분명"].strip(), entry["학교구분명"].strip()
            if (
                not name
                or campus not in {"본교", "본교/캠퍼스"}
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
                "registry_source": CATALOG,
                "status": "CANDIDATE",
                "selection": "main campus",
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
