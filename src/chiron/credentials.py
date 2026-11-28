"""Create a new owner-only token file before making a local account usable."""

import csv
import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path

from .core import ChironError


def _private_windows_acl(path: Path) -> None:
    system = Path(os.environ["SYSTEMROOT"]) / "System32"
    result = subprocess.run(
        [str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
        capture_output=True,
        check=True,
        timeout=10,
    )
    fields = next(csv.reader([result.stdout.decode("ascii", errors="replace").strip()]))
    if len(fields) != 2 or not re.fullmatch(r"S-1-\d+(?:-\d+)+", fields[1]):
        raise ChironError("TOKEN_PERMISSIONS", "Current Windows account SID could not be resolved")
    subprocess.run(
        [str(system / "icacls.exe"), str(path), "/inheritance:r", "/grant:r", f"*{fields[1]}:(F)"],
        check=True,
        capture_output=True,
        timeout=10,
    )


@contextmanager
def new_token_file(path: Path, token: str):
    path = path.expanduser().absolute()
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    created = os.fstat(descriptor)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            if os.name == "nt":
                try:
                    _private_windows_acl(path)
                except (KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
                    raise ChironError(
                        "TOKEN_PERMISSIONS", "Could not restrict access to the new file"
                    ) from exc
            stream.write((token + "\n").encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        yield
    except BaseException:
        if path.exists() and os.path.samestat(created, path.lstat()):
            path.unlink()
        raise
