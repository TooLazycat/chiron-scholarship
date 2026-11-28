"""Repeat the baseline in a new working directory on an Apple Silicon Mac with the three Python ABIs and Codex CLI."""

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

from rebuild_021 import ABIS, BASELINE, WHEEL, WHEEL_SHA, ZIP_SHA, file_hash

HERE = Path(__file__).resolve().parent
SEED_COMMIT = "dddf71eb64abc4a598724e2ab3af68de52521eaa"
SEED_WHEEL_SHA = "e6a32773d6c62d46348dc59afa1e5dc732915feb3e657c48f5ce8a65b9a86bdb"
HISTORICAL_WHEEL_SHA = "f72d6c1ae86e54153885c364d7c07f8243cad08098a7186a8daf881612ed7df9"


def execute(command, cwd, env, *, output=None, allowed=(0,)):
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, timeout=1000)
    if result.returncode not in allowed:
        raise RuntimeError(
            f"{Path(command[0]).name} {Path(command[1]).name} exited {result.returncode}: "
            + result.stderr.decode(errors="replace")[-500:]
        )
    if output:
        json.loads(result.stdout)
        output.write_bytes(result.stdout)


def reproduce(args):
    work = args.work.absolute()
    work.mkdir()
    tree = work / "source"
    clean = {
        k: v for k, v in os.environ.items() if not k.startswith("CHIRON_") and k != "PYTHONPATH"
    }
    clean.update(
        PIP_NO_INDEX="1",
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        PIP_CONFIG_FILE=os.devnull,
        PYTHONDONTWRITEBYTECODE="1",
        TZ="UTC",
        SOURCE_DATE_EPOCH="1795846221",
        PYTHONHASHSEED="0",
    )
    execute(
        ["git", "clone", "--quiet", "--no-checkout", "--no-hardlinks", "--", HERE.parents[1], tree],
        work,
        clean,
    )
    execute(["git", "checkout", "--quiet", "--detach", BASELINE], tree, clean)
    release = args.release.resolve(strict=True)
    build_python = args.build_python.absolute()
    python = Path(sys.executable)
    execute([python, tree / "scripts/verify_release.py", release, "--sha256", ZIP_SHA], tree, clean)
    with zipfile.ZipFile(release) as bundle:
        for member in bundle.namelist():
            relative = Path(member).relative_to("project-chiron")
            if relative.parts and (
                relative.parts[0] == "wheelhouses" or relative.as_posix() == "dist/" + WHEEL
            ):
                dest = work / "resources" / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(bundle.read(member))
    if args.historical_wheel:
        seed = args.historical_wheel.resolve(strict=True)
        if file_hash(seed) != HISTORICAL_WHEEL_SHA:
            raise ValueError("Unexpected historical starting wheel")
    else:
        stage = work / "seed-source"
        stage.mkdir()
        archive = subprocess.check_output(["git", "archive", SEED_COMMIT], cwd=tree)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(stage, filter="data")
        execute(
            [
                build_python,
                "-I",
                "-m",
                "pip",
                "--no-cache-dir",
                "wheel",
                "--no-index",
                "--no-build-isolation",
                "--no-deps",
                "--wheel-dir",
                work,
                ".",
            ],
            stage,
            clean,
        )
        seed = work / WHEEL
        if file_hash(seed) != SEED_WHEEL_SHA:
            raise ValueError("Rebuilt historical starting wheel did not match the known commit")
    environments = {}
    bin_dir = "bin"
    for abi in ABIS:
        runtime = getattr(args, "python_" + abi).absolute()
        kit = work / "resources/wheelhouses" / ("macos-arm64-cp" + abi)
        core, full = (work / (p + abi) for p in ("core", "sdk"))
        execute([runtime, "-m", "venv", "--without-pip", core], work, clean)
        execute([runtime, "-m", "venv", full], work, clean)
        core, full = core / bin_dir / "python", full / bin_dir / "python"
        execute(
            [
                full,
                "-I",
                "-m",
                "pip",
                "--no-cache-dir",
                "install",
                "--no-index",
                "--only-binary=:all:",
                "--require-hashes",
                "--find-links",
                kit,
                "-r",
                kit / "requirements.lock",
            ],
            work,
            clean,
        )
        execute([full, "-I", "-m", "pip", "check"], work, clean)
        environments[abi] = (core, full, kit)
        execute(
            [
                core,
                tree / "benchmarks/compatibility/gate.py",
                "--sdk-python",
                full,
                "--tests",
                "--strict-local",
                "--output",
                work / f"gate-{abi}.json",
            ],
            tree,
            clean,
        )
        for name, interpreter, kit_args in [
            (
                "sdk",
                full,
                ["--wheelhouse", kit, "--lock-sha256", file_hash(kit / "requirements.lock")],
            )
        ] + ([("core", core, [])] if abi == "312" else []):
            execute(
                [
                    interpreter,
                    tree / "benchmarks/compatibility/probe_legacy_upgrade.py",
                    "--wheel",
                    work / "resources/dist" / WHEEL,
                    "--wheel-sha256",
                    WHEEL_SHA,
                    *kit_args,
                ],
                tree,
                clean,
                output=work / f"upgrade-{name}{abi}.json",
            )
    core, full, kit = environments["314"]
    if args.skip_network:
        skipped = {
            "status": "NOT_ATTEMPTED",
            "reason": "Operator selected offline-only reproduction",
        }
        (work / "direct.json").write_text(
            json.dumps({"direct_https": skipped, "rest_loopback": skipped}), encoding="utf-8"
        )
    else:
        execute(
            [
                core,
                tree / "scripts/verify_environment.py",
                "--source",
                tree / "benchmarks/fieldwork/snu/source.json",
                "--sdk-python",
                full,
                "--strict-chain",
                "--output",
                work / "direct.json",
            ],
            tree,
            clean,
            allowed=(0, 1),
        )
    execute(
        [
            full,
            tree / "benchmarks/compatibility/release_scenario.py",
            "--initial-source",
            seed,
            "--initial-sha256",
            file_hash(seed),
            "--updated-source",
            release,
            "--updated-sha256",
            ZIP_SHA,
            "--wheelhouse",
            kit,
            "--lock-sha256",
            file_hash(kit / "requirements.lock"),
            "--bundled-update-kit",
            "--output-dir",
            work / "lifecycle",
        ],
        tree,
        clean,
    )
    execute(
        [core, HERE / "public_contract.py", "--tree", tree, "--output", work / "public.json"],
        tree,
        clean,
    )
    execute(
        [
            core,
            HERE / "rebuild_021.py",
            "--tree",
            tree,
            "--release",
            release,
            "--build-python",
            build_python,
            "--output",
            work / "build.json",
        ],
        tree,
        clean,
    )
    output = work / "baseline_021_022.json"
    execute(
        [core, HERE / "baseline_021.py", "--tree", tree, "--evidence", work, "--output", output],
        tree,
        clean,
    )
    execute(
        [
            core,
            HERE / "platform_probe.py",
            "--baseline",
            output,
            "--evidence",
            work,
            "--old-matrix",
            tree / "benchmarks/compatibility/matrix.json",
            "--output",
            work / "platform_022.json",
        ],
        tree,
        clean,
    )
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("work", "release", "build-python", *(f"python-{abi}" for abi in ABIS)):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument(
        "--historical-wheel",
        type=Path,
        help="Optional exact preflight artifact. Omit to rebuild an initial wheel from the earlier public Git commit.",
    )
    parser.add_argument(
        "--skip-network",
        action="store_true",
        help="Report HTTPS and REST as not attempted in an offline rerun",
    )
    reproduce(parser.parse_args())


if __name__ == "__main__":
    main()
