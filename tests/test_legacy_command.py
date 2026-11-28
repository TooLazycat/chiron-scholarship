import importlib.util
import os
import sys
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from chiron.cli import execute, parser
from chiron.core import ChironError
from chiron.diagnostics import doctor
from chiron.integrations.legacy_client import COMMAND_ENV, connection

from .support import WorkspaceTest


class LegacyRouteTests(WorkspaceTest):
    def test_disabled_invalid_and_explicit_routes(self):
        with patch.dict(os.environ, dict.fromkeys(COMMAND_ENV.values(), "")):
            report = doctor(self.location, probe_legacy=True)
            self.assertTrue(report["ok"])
            self.assertEqual(
                {v["status"] for v in report["legacy_connections"].values()}, {"disabled"}
            )
            fresh = self.location / "uninitialized"
            with self.assertRaises(ChironError) as disabled:
                execute(
                    parser().parse_args(
                        ["--data-dir", str(fresh), "sync-legacy", "inha", "--registry-only"]
                    )
                )
            self.assertEqual(disabled.exception.code, "LEGACY_DISABLED")
            self.assertFalse(fresh.exists())
            for args, error in [
                ({}, "LEGACY_DISABLED"),
                ({"command": Path("cmd --arg")}, "LEGACY_COMMAND"),
                ({"command": self.location}, "LEGACY_COMMAND"),
                ({"checkout": self.location}, "LEGACY_CONFIG"),
                (
                    {"command": Path(sys.executable), "python": Path(sys.executable)},
                    "LEGACY_CONFIG",
                ),
            ]:
                with self.subTest(args=args), self.assertRaises(ChironError) as raised:
                    connection("inha", **args)
                self.assertEqual(raised.exception.code, error)
        with patch.dict(os.environ, {COMMAND_ENV["inha"]: "missing-relative"}):
            self.assertEqual(
                doctor(self.location)["legacy_connections"]["inha"]["code"], "LEGACY_COMMAND"
            )
            program, args, cwd = connection("inha", self.location, Path(sys.executable))
            self.assertEqual(program, Path(sys.executable))
            self.assertEqual((args[:2], cwd), (["-I", "-B"], self.location.resolve()))
        self.assertFalse((self.location / "private.sqlite3").exists())

    @skipUnless(importlib.util.find_spec("mcp"), "Optional MCP SDK is required")
    def test_installed_command_registry_doctor_and_private_environment_isolation(self):
        from pip._vendor.distlib.scripts import ScriptMaker

        src, dest = self.location / "fixture", self.location / "공개 서버"
        src.mkdir()
        dest.mkdir()
        filename = "registry-service"
        (src / filename).write_text(
            """#!python
import os
from typing import Any
from mcp.server.fastmcp import FastMCP
app = FastMCP("registry-sample", log_level="WARNING")
@app.tool(structured_output=True)
def list_sources(enabled_only: bool = False) -> dict[str, Any]:
    if any(key in os.environ for key in ("CHIRON_TOKEN", "CHIRON_TOKEN_FILE", "CHIRON_DATA_DIR", "CHIRON_INHA_MCP_COMMAND", "EXAMPLE_PRIVATE_KEY")):
        raise ValueError("Unexpected private environment")
    return {"sources": [{"id": "fixture", "name": "공개 정보원", "official_url": "https://campus.example.org/board",
        "source_id": "fixture", "canonical_name": "공개 정보원", "listing_url": "https://campus.example.org/board"}]}
app.run(transport="stdio")
""",
            encoding="utf-8",
        )
        maker = ScriptMaker(str(src), str(dest))
        # ScriptMaker selects and quotes the active interpreter, including paths with spaces.
        (program,) = maker.make(filename)
        program = Path(program)
        program.chmod(0o700)
        env = {
            COMMAND_ENV["inha"]: str(program),
            COMMAND_ENV["radar"]: "",
            "CHIRON_TOKEN": "synthetic",
            "CHIRON_TOKEN_FILE": "synthetic",
            "CHIRON_DATA_DIR": str(self.location),
            "EXAMPLE_PRIVATE_KEY": "synthetic",
        }
        with patch.dict(os.environ, env):
            self.assertEqual(
                doctor(self.location)["legacy_connections"]["inha"]["status"],
                "configured_unverified",
            )
            verified = doctor(self.location, probe_legacy=True)
            self.assertTrue(verified["ok"], verified)
            state = verified["legacy_connections"]["inha"]
            self.assertEqual(
                (state["status"], state["registered_sources"]), ("registry_verified", 1)
            )
            for provider, command in (("inha", []), ("radar", ["--command", str(program)])):
                info = execute(
                    parser().parse_args(["sync-legacy", provider, "--registry-only", *command])
                )
                self.assertEqual((info["registered"], info["scans"]), (1, []))
        self.assertFalse((self.location / "private.sqlite3").exists())
