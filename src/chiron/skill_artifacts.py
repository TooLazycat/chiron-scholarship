"""Identify the filesystem package selected by a fixed, isolated technology probe."""

import hashlib
from importlib.machinery import SourceFileLoader
from importlib.util import find_spec
from pathlib import Path

# Serialized path + NUL + SHA-256 bytes, sorted by path, in the official wheel
# (pypdf) or matching the exact upstream release commit (defusedxml).
PACKAGE_TREES = {
    "pypdf": "be583183d7faa25d7dc8157fbf25b9729967a29a9e148d063ae33bf12d16e37c",
    "defusedxml": "6f15ebd61a0327d4ed87fafcf4f2c4c14d1f643f34256dbf9c9735dd566362c3",
}


def package_tree(root: Path):
    if not root.is_dir() or root.is_symlink():
        return None
    h = hashlib.sha256()
    size = count = 0
    for entry in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        if "__pycache__" in entry.relative_to(root).parts:
            continue
        if entry.is_symlink():
            return None
        if entry.is_dir():
            continue
        if not entry.is_file():
            return None
        size += entry.stat().st_size
        count += 1
        if size > 8_000_000 or count > 256:
            return None
        name = entry.relative_to(root.parent).as_posix()
        with entry.open("rb") as handle:
            h.update(name.encode() + b"\0" + hashlib.file_digest(handle, "sha256").digest())
    return h.hexdigest()


def reviewed_import(name):
    """Resolve without importing and hash that exact package before its first import."""
    spec = find_spec(name)
    if spec is None:
        return None, "CANDIDATE_UNAVAILABLE"
    if not isinstance(spec.loader, SourceFileLoader) or not spec.origin:
        return None, "ARTIFACT_MISMATCH"
    init = Path(spec.origin)
    root = init.parent
    if (
        init.name != "__init__.py"
        or root.name != name
        or tuple(spec.submodule_search_locations or ()) != (str(root),)
    ):
        return None, "ARTIFACT_MISMATCH"
    try:
        if package_tree(root) == PACKAGE_TREES[name]:
            return root, None
    except OSError:
        pass
    return None, "ARTIFACT_MISMATCH"
