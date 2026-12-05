import asyncio
import importlib.util
import json
import os
import shutil
import site
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path
from zipfile import ZipFile

from chiron.integrations.mcp_server import PUBLIC_TOOLS
from scripts.build_plugins import INSTALL_SKILL, SKILLS, build_plugins, plugin_version

from .support import WorkspaceTest, notice, scan

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
MANAGER = "org.project-chiron.installer/1"
SPECS = (
    ("openai", "", "mcp.json", "${PLUGIN_ROOT}"),
    ("codex-marketplace", "plugins/chiron", "codex-mcp.json", "${PLUGIN_ROOT}"),
    ("claude-code", "plugins/chiron", ".mcp.json", "${CLAUDE_PLUGIN_ROOT}"),
    ("claude-desktop", "", "manifest.json", "${__dirname}"),
    ("gemini", "", "gemini-extension.json", "${extensionPath}"),
    ("antigravity", "", "mcp_config.json", "${PLUGIN_ROOT}"),
)


def write_managed_state(prefix, directory):
    for name, info in (
        ("owner.json", {"manager": MANAGER, "prefix": str(prefix.resolve())}),
        ("current.json", {"manager": MANAGER, "data_dir": str(directory.resolve())}),
    ):
        (prefix / name).write_text(json.dumps(info), encoding="utf-8")


class PluginPackageTests(unittest.TestCase):
    def test_archive_roots_checksums_and_shared_launcher(self):
        self.assertEqual(plugin_version("1.2.3rc12"), "1.2.3-rc.12")
        self.assertEqual(plugin_version("1.2.3.dev0"), "1.2.3-dev.0")
        self.assertEqual(plugin_version("1.2.3"), "1.2.3")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            first = build_plugins(ROOT, output / "a")
            second = build_plugins(ROOT, output / "b")
            self.assertEqual(first, second)
            by_target = {record["target"]: record for record in first}
            self.assertEqual(set(by_target), {"installer-skill", *(s[0] for s in SPECS)})
            skill = (ROOT / "plugins/chiron" / INSTALL_SKILL).read_bytes()
            with ZipFile(output / "a" / by_target["installer-skill"]["file"]) as archive:
                self.assertEqual(archive.namelist(), ["chiron-install/SKILL.md"])
                self.assertEqual(archive.read("chiron-install/SKILL.md"), skill)
            for target, base, manifest, variable in SPECS:
                record = by_target[target]
                with self.subTest(target=target):
                    self.assertEqual(record["target"], target)
                    with ZipFile(output / "a" / record["file"]) as archive:
                        self.assertIsNone(archive.testzip())
                        self.assertEqual(
                            archive.read(str(Path(base, "server/launch.cjs").as_posix())),
                            (ROOT / "plugins/chiron/server/launch.cjs").read_bytes(),
                        )
                        if target != "claude-desktop":
                            for path in SKILLS:
                                self.assertEqual(
                                    archive.read(Path(base, path).as_posix()),
                                    (ROOT / "plugins/chiron" / path).read_bytes(),
                                )
                        data = json.loads(archive.read(Path(base, manifest).as_posix()))
                        server = (
                            data["server"]["mcp_config"]
                            if target == "claude-desktop"
                            else data["mcpServers"]["chiron"]
                        )
                        self.assertEqual(server["args"], [variable + "/server/launch.cjs"])
                        if target in {"claude-code", "codex-marketplace"}:
                            marketplace = (
                                ".claude-plugin/marketplace.json"
                                if target == "claude-code"
                                else ".agents/plugins/marketplace.json"
                            )
                            source = json.loads(archive.read(marketplace))["plugins"][0]["source"]
                            self.assertEqual(
                                source["path"] if isinstance(source, dict) else source,
                                "./plugins/chiron",
                            )
                        self.assertFalse(
                            any(
                                name.endswith((".sqlite3", ".db", ".pem", ".env"))
                                for name in archive.namelist()
                            )
                        )
            self.assertEqual(sum(r["file"].endswith(".mcpb") for r in first), 1)

    @unittest.skipUnless(NODE, "Node.js is required for the native client adapter")
    def test_runtime_paths_and_public_environment(self):
        source = """const api = require(process.argv[1]);
const pathFor = (platform,home,env) => api.pythonPath(platform,api.runtimePrefix(platform,home,env));
const result = [
 pathFor('darwin','/home/fixture',{}),
 pathFor('linux','/home/fixture',{XDG_DATA_HOME:'/tmp/fixture'}),
 pathFor('win32','C:\\\\Users\\\\fixture',{LOCALAPPDATA:'D:\\\\Apps'}),
 api.publicEnvironment({CHIRON_TOKEN:'fixture',CHIRON_TOKEN_FILE:'/test/token',UNRELATED_VALUE:'fixture',CHIRON_FREEZE:'1',CHIRON_DATA_DIR:process.cwd()})
];
try { api.runtimePrefix('linux','/test',{CHIRON_RUNTIME_PREFIX:'relative'}); } catch { result.push('rejected'); }
console.log(JSON.stringify(result));"""
        command = [NODE, "-e", source, str(ROOT / "plugins/chiron/server/launch.cjs")]
        outcome = subprocess.run(command, capture_output=True, text=True, check=True, timeout=10)
        mac, linux, windows, environment, relative = json.loads(outcome.stdout)
        self.assertEqual(
            mac, "/home/fixture/Library/Application Support/CHIRON-runtime/venv/bin/python"
        )
        self.assertEqual(linux, "/tmp/fixture/chiron-runtime/venv/bin/python")
        self.assertEqual(windows, r"D:\Apps\CHIRON-runtime\venv\Scripts\python.exe")
        self.assertEqual(set(environment), {"CHIRON_FREEZE", "CHIRON_DATA_DIR"})
        self.assertEqual(relative, "rejected")

    @unittest.skipUnless(NODE, "Node.js is required for the native client adapter")
    def test_missing_runtime_has_an_actionable_stderr_and_clean_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [NODE, ROOT / "plugins/chiron/server/launch.cjs"],
                capture_output=True,
                text=True,
                env={**os.environ, "CHIRON_RUNTIME_PREFIX": tmp},
                timeout=10,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("CHIRON_RUNTIME_PREFIX", result.stderr)

    @unittest.skipUnless(NODE, "Node.js is required for the native client adapter")
    def test_conflicting_path_and_incomplete_managed_state_stop_before_launch(self):
        launcher = ROOT / "plugins/chiron/server/launch.cjs"
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            prefix, data, other = stage / "runtime", stage / "data", stage / "other"
            venv.EnvBuilder(with_pip=False).create(prefix / "venv")
            data.mkdir()
            other.mkdir()
            (data / "public.sqlite3").touch()
            write_managed_state(prefix, data)

            def check(message, **options):
                env = {
                    key: value
                    for key, value in os.environ.items()
                    if key.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}
                }
                env.update(CHIRON_RUNTIME_PREFIX=str(prefix), **options)
                result = subprocess.run(
                    [NODE, launcher], capture_output=True, text=True, env=env, timeout=10
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn(message, result.stderr)
                self.assertNotIn("fixture-private-value", result.stderr)
                self.assertFalse((other / "public.sqlite3").exists())

            accepted = subprocess.run(
                [
                    NODE,
                    "-e",
                    "console.log(require(process.argv[1]).managedDataDirectory(...process.argv.slice(2)))",
                    launcher,
                    prefix,
                    data,
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            self.assertEqual(Path(accepted.stdout.strip()), data.resolve())
            check("CHIRON_DATA_DIR differs", CHIRON_DATA_DIR=str(other))
            (prefix / "owner.json").write_text(
                json.dumps({"manager": MANAGER, "prefix": str(other)}), encoding="utf-8"
            )
            check("ownership")
            write_managed_state(prefix, data)
            (prefix / "current.json").write_text('"fixture-private-value', encoding="utf-8")
            check("current.json")
            (prefix / "current.json").unlink()
            check("current.json")
            write_managed_state(prefix, data)
            (data / "public.sqlite3").unlink()
            check("public database is unavailable")
            self.assertFalse((data / "public.sqlite3").exists())


@unittest.skipUnless(
    NODE and importlib.util.find_spec("mcp"), "optional MCP SDK and Node.js required"
)
class PluginProtocolTests(WorkspaceTest):
    def test_each_packaged_client_entry_calls_the_same_public_database(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        output = self.location / "bundles"
        packages = {x["target"]: x["file"] for x in build_plugins(ROOT, output)}
        item = notice("plugin-test", title="공통 플러그인 테스트 공고")
        self.store.apply([scan(item)])
        prefix = Path(self.enterContext(tempfile.TemporaryDirectory())) / "managed runtime"
        env = prefix / "venv"
        venv.EnvBuilder(with_pip=False).create(env)
        site_dir = (
            env / "Lib/site-packages"
            if os.name == "nt"
            else env / f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
        )
        site_dir.mkdir(parents=True, exist_ok=True)
        # Bind only the already available test project/SDK to a temporary runtime. No client is installed.
        module_root = Path(importlib.util.find_spec("chiron").origin).resolve().parents[1]
        bindings = [str(module_root)]
        # Windows용 MCP의 pywin32는 설치된 .pth를 읽어야 모듈과 DLL을 찾는다.
        for dependency_dir in site.getsitepackages():
            bindings.append(f"import site; site.addsitedir({dependency_dir!r})")
        (site_dir / "test-environment.pth").write_text("\n".join(bindings) + "\n", encoding="utf-8")
        write_managed_state(prefix, self.location)

        async def check(target, base, manifest, variable):
            extraction = self.location / target
            with ZipFile(output / packages[target]) as archive:
                archive.extractall(extraction)
            directory = extraction / base
            data = json.loads((directory / manifest).read_text(encoding="utf-8"))
            server = (
                data["server"]["mcp_config"]
                if target == "claude-desktop"
                else data["mcpServers"]["chiron"]
            )
            arguments = [arg.replace(variable, str(directory)) for arg in server["args"]]
            params = StdioServerParameters(
                command=NODE if server["command"] == "node" else server["command"],
                args=arguments,
                cwd=str(extraction),
                env={
                    "CHIRON_RUNTIME_PREFIX": str(prefix),
                    "CHIRON_TOKEN": "unused-fixture",
                },
            )
            async with (
                asyncio.timeout(15),
                stdio_client(params) as (reader, writer),
                ClientSession(reader, writer) as peer,
            ):
                hello = await peer.initialize()
                self.assertEqual(hello.serverInfo.name, "chiron-mcp")
                tools = await peer.list_tools()
                self.assertEqual({tool.name for tool in tools.tools}, PUBLIC_TOOLS)
                response = await peer.call_tool("search_opportunities", {"keyword": item.title})
                self.assertFalse(response.isError)
                self.assertEqual([x["id"] for x in response.structuredContent["items"]], [item.key])

        for spec in SPECS:
            with self.subTest(target=spec[0]):
                asyncio.run(check(*spec))
        self.assertFalse((self.location / "private.sqlite3").exists())
