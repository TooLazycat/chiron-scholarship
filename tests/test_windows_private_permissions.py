import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from chiron.credentials import _private_windows_acl


@unittest.skipUnless(os.name == "nt", "Windows DACL test")
class WindowsOwnerOnly(unittest.TestCase):
    def test_replace_explicit_ace_and_inherit_single_owner(self):
        """0700 on Windows additionally grants Administrators; non-owner grants must be removed."""
        system = Path(os.environ["SYSTEMROOT"]) / "System32"
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "packet"
            directory.mkdir(mode=0o700)
            # A pre-existing explicit Users grant survives an inheritance-only reset.
            subprocess.run(
                [str(system / "icacls.exe"), str(directory), "/grant", "*S-1-5-32-545:(RX)"],
                check=True,
                capture_output=True,
            )
            _private_windows_acl(directory)
            nested = directory / "nested"
            nested.mkdir()
            child = nested / "document"
            child.write_bytes(b"synthetic")
            # An unrelated explicit file ACE is replaced as well.
            subprocess.run(
                [str(system / "icacls.exe"), str(child), "/grant", "*S-1-5-32-545:(R)"],
                check=True,
                capture_output=True,
            )
            _private_windows_acl(child)
            script = r"""
$ErrorActionPreference = 'Stop'
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$root = $env:CHIRON_QA_PRIVATE_ROOT
foreach ($path in @($root) + [IO.Directory]::GetFileSystemEntries($root,'*',[System.IO.SearchOption]::AllDirectories)) {
    if ([IO.Directory]::Exists($path)) {
        $acl = [IO.Directory]::GetAccessControl($path)
    } else {
        $acl = [IO.File]::GetAccessControl($path)
    }
    $rules = @($acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))
    if (!$rules.Count) { throw 'empty DACL' }
    foreach ($r in $rules) {
        if ($r.IdentityReference.Value -ne $sid.Value -or $r.AccessControlType -ne 'Allow') { throw 'unexpected DACL entry' }
    }
    if ($path -eq $root -and !$acl.AreAccessRulesProtected) { throw 'packet DACL is not protected' }
}
"""
            subprocess.run(
                [
                    str(system / "WindowsPowerShell/v1.0/powershell.exe"),
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    script,
                ],
                env=os.environ | {"CHIRON_QA_PRIVATE_ROOT": str(directory)},
                check=True,
                timeout=30,
            )
