"""Generate the offline, national district index from two independently pinned inputs."""

import argparse
import csv
import hashlib
import io
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path

LAND_SHA = "e5657d4b53a16f72e42e9c0d91e84ff2d647e70dc56b9408da6fd057d0da45c3"
MOIS_SHA = "d6dec8b6975fb48ded767be099b8486c7327611e5fd6e62d6b0014ef8ad7136a"
MEMBER_SHA = "2aa463eed57c32598277241635b6adf2197810b9ac05485f18ce096c0cfa3e56"
LAND_PUBLISHED = "2026-07-29"
AUDIT_DATE = "2026-11-11"


def pinned(data, expected):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Source SHA-256 mismatch")
    return data


def generate(land_file, mois_archive):
    land = pinned(land_file.read_bytes(), LAND_SHA).decode("utf-8-sig")
    with zipfile.ZipFile(io.BytesIO(pinned(mois_archive.read_bytes(), MOIS_SHA))) as archive:
        (member,) = [i for i in archive.namelist() if "KIKcd_B." in i and not i.endswith(".xlsx")]
        audit = pinned(archive.read(member), MEMBER_SHA)
    history = defaultdict(set)
    current = defaultdict(set)
    active_codes = {}
    for line in audit.splitlines()[1:]:
        code = line[:10].decode("ascii")
        if not code.endswith("00000"):
            continue
        province = line[11:41].decode("cp949").strip()
        district = line[42:72].decode("cp949").strip()
        path = tuple([province, *district.split()])
        start = date.fromisoformat(line[135:143].decode()).isoformat()
        end = line[144:152].strip().decode()
        if max(start.replace("-", ""), end) > LAND_PUBLISHED.replace("-", ""):
            raise ValueError("District scope changed after the licensed snapshot")
        for offset in range(len(path)):
            history[path[offset:]].add(path)
            if not end:
                current[path[offset:]].add(path)
        if not end:
            active_codes[code] = (path, start)

    lines = [
        '"""Verified district paths from MOLIT dataset 15063424. See regions/build.py."""',
        "",
        f'VALIDATED_FROM = "{LAND_PUBLISHED}"',
        f'VALIDATED_THROUGH = "{AUDIT_DATE}"',
        "# Full name, earliest supported date, shortest unique suffix length now and historically.",
        "DISTRICTS = (",
    ]
    records = csv.DictReader(io.StringIO(land))
    for row in sorted(records, key=lambda r: r["법정동코드"]):
        code = row["법정동코드"]
        if not code.endswith("00000") or row["읍면동명"] or row["리명"]:
            continue
        audited = active_codes.get(code)
        if not audited:
            continue
        path, audited_start = audited
        if path[0] != row["시도명"] or "".join(path[1:]) != row["시군구명"].replace(" ", ""):
            continue
        # Both sources must actually name the same path. The audit supplies only
        # word boundaries, uniqueness checks and a veto on conflicting dates.
        start = row["생성일자"]
        if date.fromisoformat(start).isoformat() != audited_start:
            start = LAND_PUBLISHED
        name = " ".join(path)
        widths = [
            next(i for i in range(1, len(path) + 1) if index[path[-i:]] == {path})
            for index in (current, history)
        ]
        lines.append(f'    ("{name}", "{start}", {widths[0]}, {widths[1]}),')
    lines.append(")")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("land_csv", type=Path)
    parser.add_argument("mois_zip", type=Path)
    args = parser.parse_args()
    print(generate(args.land_csv, args.mois_zip), end="")
