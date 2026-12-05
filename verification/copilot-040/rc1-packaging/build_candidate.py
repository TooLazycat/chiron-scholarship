"""Build and re-read an unpublished RC kit from a single Git commit using reviewed offline wheels."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import venv
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
VERSION = "0.4.0rc1"
V033 = "db2ded42d7afb04feb966f1137c92017aace879afa901107065371361b8f3b56"
LABEL = "macos-arm64-cp314"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def emit(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def freeze(work, commit, version=VERSION):
    require(re.fullmatch("[a-f0-9]{40}", commit), "Provide the full commit")
    tree = work / "source"
    tree.mkdir()
    for args in (
        ("init", "--quiet"),
        ("fetch", "--quiet", "--no-tags", "--depth=1", str(ROOT), commit),
        ("checkout", "--quiet", "--detach", "FETCH_HEAD"),
    ):
        subprocess.run(["git", *args], cwd=tree, check=True)
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tree, text=True).strip()
    require(actual == commit, "Incorrect Git snapshot")
    require(
        tomllib.loads((tree / "pyproject.toml").read_text())["project"]["version"] == version,
        "Incorrect version",
    )
    return tree


def wheelhouse(work, baseline):
    require(sha(baseline) == V033, "Unexpected baseline public installer")
    directory = work / LABEL
    directory.mkdir()
    with ZipFile(baseline) as z:
        manifest = json.loads(z.read("project-chiron/RELEASE-MANIFEST.json"))
        for name, digest in manifest["files"].items():
            if name.startswith("wheelhouses/" + LABEL + "/"):
                content = z.read("project-chiron/" + name)
                require(
                    hashlib.sha256(content).hexdigest() == digest, "Baseline wheelhouse mismatch"
                )
                (directory / Path(name).name).write_bytes(content)
    return directory


def compare_release_sbom(full, target):
    # The shipped Core inventory covers three ABI targets. Compare the exact packaged subset.
    require(
        {k: v for k, v in full.items() if k != "components"}
        == {k: v for k, v in target.items() if k != "components"},
        "Core SBOM metadata mismatch",
    )
    bundled = {r["bom-ref"]: r for r in full["components"]}
    actual = {r["bom-ref"]: r for r in target["components"]}
    require(actual.keys() == bundled.keys(), "Core SBOM component mismatch")

    def fields(d):
        return {k: v for k, v in d.items() if k != "externalReferences"}

    for key, row in actual.items():
        require(fields(row) == fields(bundled[key]), "Core SBOM package metadata mismatch")
        expected = [
            {k: v for k, v in r.items() if k != "comment"}
            for r in bundled[key]["externalReferences"]
            if LABEL in r["comment"]
        ]
        got = [{k: v for k, v in r.items() if k != "comment"} for r in row["externalReferences"]]
        require(got == expected, "Core SBOM wheel reference mismatch")


def build(work, commit, baseline, dev_zip, extra, release_root, *, version=VERSION, from_rc1=False):
    tree = freeze(work, commit, version)

    def run(*cmd):
        return subprocess.check_output(list(map(str, cmd)), cwd=tree)

    kit = work / "kit"
    kit.mkdir()
    source = kit / f"project-chiron-{version}-source.zip"
    run(
        "git",
        "archive",
        "--format=zip",
        f"--prefix=project-chiron-{version}/",
        f"--output={source}",
        commit,
    )
    with ZipFile(source) as z:
        require(z.comment.decode() == commit and z.testzip() is None, "Invalid source archive")
    house = wheelhouse(work, baseline)
    dist = (
        sys.executable,
        "scripts/build_distribution.py",
        "--public",
        "--revision",
        commit,
        "--wheelhouse",
        f"{LABEL}={house}",
        "--output",
    )
    receipt = json.loads(run(*dist, kit / "public"))
    require(
        receipt["commit"] == commit and receipt == json.loads(run(*dist, work / "rebuild")),
        "Independent wheel or installer differed",
    )
    public = next((kit / "public").glob("*.zip"))
    wheel = next((kit / "public").glob("*.whl"))
    for name, row in receipt["files"].items():
        require(sha(kit / "public" / name) == row["sha256"], "Public build receipt mismatch")
    run(sys.executable, "scripts/verify_release.py", public, "--sha256", sha(public))
    clients = kit / "client-packages"
    run(sys.executable, "scripts/build_plugins.py", "--root", tree, "--output", clients)
    sbom = kit / "release-sbom.cdx.json"
    shutil.copyfile(tree / "configs/release-sbom.cdx.json", sbom)
    native = kit / f"runtime-{LABEL}.cdx.json"
    run(
        sys.executable,
        "scripts/build_sbom.py",
        "--wheelhouse",
        f"{LABEL}={house}",
        "--output",
        native,
    )
    compare_release_sbom(json.loads(sbom.read_bytes()), json.loads(native.read_bytes()))
    with ZipFile(public) as z:
        require(
            json.loads(z.read("project-chiron/RELEASE-MANIFEST.json"))["git_commit"] == commit,
            "Wrong bundled product",
        )
        require(
            z.read("project-chiron/dist/" + wheel.name) == wheel.read_bytes(),
            "Embedded wheel mismatch",
        )
        require(len(list(clients.iterdir())) == 7, "Expected seven client packages")
        for c in clients.iterdir():
            require(
                z.read("project-chiron/dist/plugins/" + c.name) == c.read_bytes(),
                "Embedded client mismatch",
            )
        require(
            z.read("project-chiron/configs/release-sbom.cdx.json") == sbom.read_bytes(),
            "Embedded SBOM mismatch",
        )
    study = "verification/copilot-040/"
    dependencies = tree / study / "dependencies"
    optional_dir = work / "optional"
    run(
        sys.executable,
        "scripts/copilot_sbom.py",
        "--wheelhouse",
        extra,
        "--replay-snapshot",
        dependencies / "public-index.json",
        "--output",
        optional_dir,
    )
    optional = kit / "application-extras-sbom.cdx.json"
    shutil.copyfile(optional_dir / "optional.cdx.json", optional)
    require(
        json.loads(optional.read_bytes())["metadata"]["component"]["version"] == version,
        "Stale optional SBOM",
    )
    if from_rc1:
        fresh = work / "standalone"
        venv.EnvBuilder(with_pip=True).create(fresh)
        python = fresh / "bin/python"
        run(
            python,
            "-Im",
            "pip",
            "--isolated",
            "install",
            "--no-index",
            "--find-links",
            house,
            "--find-links",
            extra,
            str(wheel) + "[mcp,application-documents]",
        )
        run(python, "-Im", "pip", "check")
        packet = json.loads(run(python, "-EB", study + "native_packet.py"))
        require(
            packet["version"] == version and packet["protected_documents"] == 8,
            "Standalone wheel did not produce eight private outputs",
        )
        emit(kit / "fresh-application.json", packet)
    v033_report = kit / "upgrade-from-v033.json"
    run(
        sys.executable,
        study + "upgrade.py",
        "--source",
        baseline,
        "--candidate",
        public,
        "--sha256",
        sha(public),
        "--output",
        v033_report,
    )
    dev_report = kit / ("upgrade-from-rc1.json" if from_rc1 else "upgrade-from-dev.json")
    run(
        sys.executable,
        study + "rc1-packaging/upgrade_dev.py",
        *(["--from-rc1"] if from_rc1 else []),
        "--source",
        dev_zip,
        "--candidate",
        public,
        "--sha256",
        sha(public),
        "--extra-wheels",
        extra,
        "--output",
        dev_report,
    )
    for p in (v033_report, dev_report):
        report = json.loads(p.read_bytes())
        require(
            report["candidate_commit"] == commit and all(report["checks"].values()),
            "Upgrade report mismatch",
        )
    paths = sorted([source, wheel, public, sbom, native, optional, *clients.iterdir()])
    assets = [
        dict(file=p.relative_to(kit).as_posix(), bytes=p.stat().st_size, sha256=sha(p))
        for p in paths
    ]
    identity = dict(
        schema="chiron.rc-distribution/1",
        version=version,
        git_commit=commit,
        release_status="unpublished_candidate",
        offline_wheelhouse=LABEL,
        source_git_archive_verified=True,
        repeat_install_zip_and_wheel_byte_identical=True,
        embedded_wheel_and_seven_clients_byte_identical=True,
        core_sbom_cp314_artifacts_rebuilt=True,
        optional_sbom_replayed_development_advisory_snapshot=True,
        optional_packages_shipped_in_installer=False,
        files=assets,
    )
    if from_rc1:
        (kit / "SHA256SUMS").write_text(
            "".join(f"{row['sha256']}  {row['file']}\n" for row in assets), encoding="ascii"
        )
    emit(kit / "checksums.json", assets)
    emit(kit / "identity.json", identity)
    emit(kit / "distribution.json", receipt)
    final = release_root / commit
    require(not final.exists(), "Refusing to overwrite an existing candidate")
    release_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="staging-", dir=release_root) as folder:
        saved = Path(folder) / "kit"
        shutil.copytree(kit, saved)
        for row in assets:
            require(sha(saved / row["file"]) == row["sha256"], "Staged asset mismatch")
        saved.rename(final)
    for row in assets:
        require(sha(final / row["file"]) == row["sha256"], "Saved asset mismatch")
    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    for name in ("baseline", "dev-zip", "extra-wheels", "release-root"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="chiron-release-candidate-") as tmp:
        print(
            build(
                Path(tmp),
                args.commit,
                args.baseline.resolve(),
                args.dev_zip.resolve(),
                args.extra_wheels.resolve(),
                args.release_root.resolve(),
            )
        )
