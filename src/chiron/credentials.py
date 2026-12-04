"""Create a new owner-only token file before making a local account usable."""

import csv
import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path

from .core import ChironError


def _windows_user_sid() -> str:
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
    return fields[1]


def _private_windows_acl(path: Path) -> None:
    """Replace inherited *and explicit* allow entries before populating a private object."""
    import ctypes
    from ctypes import wintypes

    if path.is_symlink() or path.is_junction():
        raise ChironError("LOCAL_PATH", "Private Windows storage may not redirect")
    rights = "OICI" if path.is_dir() else ""
    sddl = f"D:P(A;{rights};FA;;;{_windows_user_sid()})"
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(pointer),
        ctypes.POINTER(wintypes.DWORD),
    ]
    convert.restype = wintypes.BOOL
    get_dacl = advapi.GetSecurityDescriptorDacl
    get_dacl.argtypes = [
        pointer,
        ctypes.POINTER(wintypes.BOOL),
        ctypes.POINTER(pointer),
        ctypes.POINTER(wintypes.BOOL),
    ]
    get_dacl.restype = wintypes.BOOL
    set_security = advapi.SetNamedSecurityInfoW
    set_security.argtypes = [
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        pointer,
        pointer,
        pointer,
        pointer,
    ]
    set_security.restype = wintypes.DWORD
    free = kernel.LocalFree
    free.argtypes = [pointer]
    free.restype = pointer
    descriptor = pointer()
    if not convert(sddl, 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        present, defaulted, dacl = wintypes.BOOL(), wintypes.BOOL(), pointer()
        if not get_dacl(
            descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if not present.value or not dacl.value:
            raise ChironError("TOKEN_PERMISSIONS", "Missing owner-only Windows DACL")
        # SE_FILE_OBJECT, PROTECTED_DACL_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION.
        # Preserve ownership and SACL; new children inherit only the account's full control.
        error = set_security(str(path), 1, 0x80000004, None, None, dacl, None)
        if error:
            raise ctypes.WinError(error)
    finally:
        free(descriptor)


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
