"""Compare explicitly declared Korean administrative areas without geocoding user addresses."""

import unicodedata

from ._kr_districts import DISTRICTS, VALIDATED_FROM, VALIDATED_THROUGH

_PROVINCES = {
    "서울": "서울특별시",
    "서울시": "서울특별시",
    "인천": "인천광역시",
    "부산": "부산광역시",
    "대구": "대구광역시",
    "광주": "광주광역시",
    "대전": "대전광역시",
    "울산": "울산광역시",
    "세종": "세종특별자치시",
    "경기": "경기도",
    "강원": "강원특별자치도",
    "충북": "충청북도",
    "충남": "충청남도",
    "전북": "전북특별자치도",
    "전남": "전라남도",
    "경북": "경상북도",
    "경남": "경상남도",
    "제주": "제주특별자치도",
}
_PATHS = {}
_SUFFIXES = {}
for label, start, current_width, historical_width in DISTRICTS:
    path = tuple(label.split())
    _PATHS[path] = start
    for width in range(1, len(path)):
        _SUFFIXES.setdefault(path[-width:], []).append(
            (path, start, current_width, historical_width)
        )

_CURRENT_ROOTS = {p[0] for p in _PATHS if len(p) == 1}
_KNOWN_ROOTS = (
    _CURRENT_ROOTS
    | set(_PROVINCES.values())
    | {
        "강원도",
        "전라북도",
        "제주도",
        "부산직할시",
        "대구직할시",
        "광주직할시",
        "인천직할시",
        "대전직할시",
    }
)


def _parts(raw):
    parts = unicodedata.normalize("NFKC", raw).casefold().split()
    if parts:
        parts[0] = _PROVINCES.get(parts[0], parts[0])
    return tuple(parts)


def source_region_label(text):
    """Retain the notice's spelling and normalize spaces only after checking its scope."""
    parts = _parts(text)
    if len(parts) == 1:
        if parts[0] in _KNOWN_ROOTS or parts[0].endswith(("시", "도", "군", "구")):
            return " ".join(text.split())
    elif parts in _PATHS or parts in _SUFFIXES:
        return " ".join(text.split())
    return None


def _resolve(parts, as_of, since):
    if not parts:
        return None
    if parts[0] in _KNOWN_ROOTS:
        # Require a supported city/district chain for a more specific declaration.
        # Never project a withdrawn provincial label through a successor.
        district = parts
        if len(parts) > 1 and parts not in _PATHS:
            for depth in range(len(parts) - 1, 1, -1):
                if parts[:depth] in _PATHS and parts[depth].endswith(("동", "읍", "면", "리")):
                    district = parts[:depth]
                    break
            else:
                return None
        if as_of and district in _PATHS and (since or as_of) < _PATHS[district]:
            return None
        if as_of and district[0] not in _CURRENT_ROOTS and as_of >= VALIDATED_FROM:
            return None
        return parts
    if parts not in _SUFFIXES:
        return None
    if as_of and as_of > VALIDATED_THROUGH:
        return None
    for path, start, current, historical in _SUFFIXES[parts]:
        in_audited_interval = as_of and VALIDATED_FROM <= (since or as_of) <= as_of
        required_width = current if in_audited_interval else historical
        if len(parts) >= required_width and (not as_of or start <= (since or as_of)):
            return path
    return None


def compare_region(declared, required, *, as_of=None, since=None):
    """Return True, False, or None when jurisdiction, specificity or date is unresolved."""
    owner = _parts(declared)
    target = _parts(required)
    # Preserve v0.3.3's literal city match for local/synthetic city labels both
    # parties explicitly name. Districts with duplicate names require a parent.
    if (
        len(owner) == 1
        and owner == target
        and owner not in _SUFFIXES
        and owner[0] not in _KNOWN_ROOTS
        and owner[0].endswith("시")
    ):
        return True
    left, right = (_resolve(value, as_of, since) for value in (owner, target))
    if not left or not right:
        return None
    if left[0] != right[0]:
        # A renamed or reorganized province has no implied successor. For dates
        # before either current label took effect, the sources do not prove disjointness.
        if as_of and as_of > VALIDATED_THROUGH:
            return None
        if left[0] not in _CURRENT_ROOTS or right[0] not in _CURRENT_ROOTS:
            return None
        if as_of and any(_PATHS[(root,)] > (since or as_of) for root in (left[0], right[0])):
            return None
        return False
    for i, (actual, needed) in enumerate(zip(left, right, strict=False), 1):
        if actual != needed:
            if as_of and as_of > VALIDATED_THROUGH:
                return None
            return False if left[:i] in _PATHS and right[:i] in _PATHS else None
    return True if len(right) <= len(left) else None
