"""Keep the access controls of a client's existing configuration during replacement."""

import ctypes
import os
import stat
import sys
from pathlib import Path


def _windows_dacl(source, replacement):
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    get_security = advapi.GetFileSecurityW
    get_security.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    get_security.restype = wintypes.BOOL
    set_security = advapi.SetFileSecurityW
    set_security.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
    set_security.restype = wintypes.BOOL
    size = wintypes.DWORD()
    dacl = 0x04  # DACL_SECURITY_INFORMATION
    get_security(str(source), dacl, None, 0, ctypes.byref(size))
    if size.value == 0 or ctypes.get_last_error() != 122:  # ERROR_INSUFFICIENT_BUFFER
        raise ctypes.WinError(ctypes.get_last_error())
    descriptor = ctypes.create_string_buffer(size.value)
    if not get_security(str(source), dacl, descriptor, size, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    # Protect the still-empty temporary file from acquiring broader inherited entries.
    if not set_security(str(replacement), dacl | 0x80000000, descriptor):
        raise ctypes.WinError(ctypes.get_last_error())


def copy_access(source: Path, replacement: Path, destination_fd: int) -> None:
    if os.name == "nt":
        _windows_dacl(source, replacement)
        return
    with source.open("rb") as original:
        source_fd = original.fileno()
        previous = os.fstat(source_fd)
        temporary = os.fstat(destination_fd)
        if (previous.st_uid, previous.st_gid) != (temporary.st_uid, temporary.st_gid):
            os.fchown(destination_fd, previous.st_uid, previous.st_gid)
        os.fchmod(destination_fd, stat.S_IMODE(previous.st_mode))
        if sys.platform == "darwin":
            copy = ctypes.CDLL(None, use_errno=True).fcopyfile
            copy.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
            copy.restype = ctypes.c_int
            # copyfile.h: COPYFILE_ACL | COPYFILE_XATTR. Preserve the new content's mtime.
            if copy(source_fd, destination_fd, None, 0x01 | 0x04) != 0:
                code = ctypes.get_errno()
                raise OSError(code, os.strerror(code))
        elif sys.platform.startswith("linux"):
            # On Linux extended POSIX ACLs and security labels are filesystem xattrs.
            src_attrs = {key: os.getxattr(source_fd, key) for key in os.listxattr(source_fd)}
            dst_attrs = {
                key: os.getxattr(destination_fd, key) for key in os.listxattr(destination_fd)
            }
            for key in dst_attrs.keys() - src_attrs.keys():
                os.removexattr(destination_fd, key)
            for key, value in src_attrs.items():
                if dst_attrs.get(key) != value:
                    os.setxattr(destination_fd, key, value)
        else:
            raise OSError("Unsupported file access controls on this platform")


def replace_config(replacement: Path, destination: Path, *, existing: bool) -> None:
    if not existing:
        # Publish only while the destination is absent, including non-CHIRON writers.
        if os.name == "nt":
            os.rename(replacement, destination)
        else:
            os.link(replacement, destination)
        return
    if os.name != "nt":
        os.replace(replacement, destination)
        return
    from ctypes import wintypes

    replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
    replace.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    replace.restype = wintypes.BOOL
    # Zero flags preserve the original DACL, security resource attributes, and named streams.
    if not replace(str(destination), str(replacement), None, 0, None, None):
        raise ctypes.WinError(ctypes.get_last_error())
