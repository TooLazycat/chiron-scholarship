"""Check permissions of an actual installed-wheel synthetic application packet."""

import json
import os
import platform
import subprocess
import sysconfig
import tempfile
from pathlib import Path

from evaluate import FIXTURE, notice, setup

import chiron

WINDOWS_ACL = """
$ErrorActionPreference = 'Stop'
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$dir = $env:CHIRON_QA_PACKET
$paths = @($dir) + [System.IO.Directory]::GetFileSystemEntries(
    $dir, '*', [System.IO.SearchOption]::AllDirectories)
foreach ($path in $paths) {
    if ([System.IO.Directory]::Exists($path)) {
        $acl = [System.IO.Directory]::GetAccessControl($path)
    } else {
        $acl = [System.IO.File]::GetAccessControl($path)
    }
    $ownerAllowed = $false
    foreach ($rule in $acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier])) {
        if ($rule.AccessControlType -eq 'Allow') {
            if ($rule.IdentityReference.Value -ne $sid) {
                throw 'Application packet has a non-owner access rule.'
            }
            $ownerAllowed = $true
        }
    }
    if (!$ownerAllowed) { throw 'Application packet lacks owner access.' }
}
"""


def main():
    location = Path(chiron.__file__).resolve()
    if not location.is_relative_to(Path(sysconfig.get_path("purelib")).resolve()):
        raise RuntimeError("Import did not use the installed candidate wheel")
    with tempfile.TemporaryDirectory() as temp:
        _service, _owner, copilot = setup(Path(temp))
        task = FIXTURE["tasks"][0]
        key = task["key"]
        copilot.start(key, notice(task), synthetic=True)
        copilot.analyze(key)
        copilot.select(key)
        packet = copilot.generate(key)["packet"]
        files = [Path(item["path"]) for item in packet["files"]]
        if len(files) != 8 or len({path.parent for path in files}) != 1:
            raise RuntimeError("Expected one packet containing eight document exports")
        directory = files[0].parent
        if os.name == "nt":
            shell = (
                Path(os.environ["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            )
            subprocess.run(
                [str(shell), "-NoProfile", "-NonInteractive", "-Command", WINDOWS_ACL],
                env=os.environ | {"CHIRON_QA_PACKET": str(directory)},
                check=True,
                timeout=30,
            )
        elif any(
            p.stat().st_uid != os.getuid() or p.stat().st_mode & 0o077
            for p in (directory, *directory.rglob("*"))
        ):
            raise RuntimeError("Application packet is accessible to another POSIX user or group")
        print(
            json.dumps(
                {
                    "platform": platform.system(),
                    "machine": platform.machine(),
                    "version": chiron.__version__,
                    "protected_documents": len(files),
                }
            )
        )


if __name__ == "__main__":
    main()
