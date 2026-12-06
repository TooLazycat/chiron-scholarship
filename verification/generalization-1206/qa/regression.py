"""고정한 개발판 소스에서 DB, 권한과 두 MCP 전송 경로를 회귀 시험한다."""

import json
import os
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PRODUCT = "cd41fb656b36c6058b94fc99c13a959a6ca04ac9"
TREE = "9ae7a7d608fe888be632e214b5a37a577692dae8"
TARGETS = [
    "tests.test_jobs_v02.MigrationTests",
    "tests.test_qualification_records.QualificationMigration",
    "tests.test_qualification_mcp.QualificationWorkflow.test_scope_rotation_and_revocation",
    "tests.test_qualification_mcp.QualificationWorkflow.test_stdio_reopens_the_granted_local_profile",
    "tests.test_remote_mcp.RemoteProtocolTests.test_two_sdk_clients_and_stdio_tool_parity",
    "tests.test_remote_auth.RequestAuthorizationTests."
    "test_stateless_private_http_sdk_two_accounts_challenges_and_discovery",
]


def verify_source():
    git = subprocess.check_output
    if git(["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True).splitlines() != [PRODUCT, TREE]:
        raise ValueError("동결된 제품 커밋과 트리에서만 실행하세요.")
    if git(["git", "status", "--porcelain"]):
        raise ValueError("깨끗한 제품 사본이 필요합니다.")


def run():
    verify_source()
    root = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="개발판 회귀 ") as directory:
        for name in list(os.environ):
            if name not in {"PATH", "LANG", "TZ"}:
                os.environ.pop(name)
        os.environ.update(
            HOME=directory,
            TMPDIR=directory,
            PYTHONPATH=os.pathsep.join((str(root / "src"), str(root))),
            PYTHONDONTWRITEBYTECODE="1",
            PIP_NO_INDEX="1",
        )
        tempfile.tempdir = directory
        sys.path[:0] = [str(root / "src"), str(root)]
        loader = unittest.defaultTestLoader
        cases = loader.loadTestsFromNames(TARGETS)
        ids = unittest_ids(cases)
        result = unittest.TextTestRunner(verbosity=2).run(cases)
        if not result.wasSuccessful() or result.skipped or result.testsRun != 8:
            raise RuntimeError("회귀 시험 8건 모두 통과해야 합니다.")
    print(
        json.dumps(
            {
                "product": PRODUCT,
                "tree": TREE,
                "system": platform.system(),
                "architecture": platform.machine(),
                "python": platform.python_version(),
                "test_ids": ids,
                "passed": result.testsRun,
                "skipped": len(result.skipped),
                "status": "passed",
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def unittest_ids(suite):
    ids = []
    for case in suite:
        if isinstance(case, unittest.TestSuite):
            ids.extend(unittest_ids(case))
        else:
            ids.append(case.id())
    return ids


if __name__ == "__main__":
    run()
