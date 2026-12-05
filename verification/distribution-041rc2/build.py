"""고정 커밋을 두 번 독립 빌드하고 모든 산출물의 지문을 확인한다."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "verification/copilot-040/rc1-packaging"))
from build_candidate import LABEL, compare_release_sbom, freeze, require, sha  # noqa: E402

VERSION = "0.4.1rc2"
V040 = "48afe7629ca176fc3a0d6c5fd8c0f2b2ce9f0de3b0a54864bb0b95e9a56b75b4"
CLIENTS = {
    "openai",
    "codex-marketplace",
    "claude-code",
    "claude-desktop",
    "gemini",
    "antigravity",
    "installer-skill",
}


def inventory(folder):
    return {
        p.relative_to(folder).as_posix(): sha(p) for p in sorted(folder.rglob("*")) if p.is_file()
    }


def build(work, commit, baseline, extras):
    tree = freeze(work, commit, VERSION)

    def run(*cmd):
        return subprocess.check_output(
            [str(x) for x in cmd], cwd=tree, env=os.environ | {"TZ": "UTC"}
        )

    kit = work / "kit"
    kit.mkdir()
    house = work / LABEL
    house.mkdir()
    with ZipFile(baseline) as archive:
        prefix = "project-chiron/wheelhouses/" + LABEL + "/"
        for member in archive.infolist():
            if member.filename.startswith(prefix) and not member.is_dir():
                name = member.filename.removeprefix(prefix)
                require(name == Path(name).name, "오프라인 의존성 경로가 올바르지 않습니다.")
                with (house / name).open("xb") as output:
                    output.write(archive.read(member))

    dist = json.loads(
        run(
            sys.executable,
            "scripts/build_distribution.py",
            "--public",
            "--revision",
            commit,
            "--wheelhouse",
            f"{LABEL}={house}",
            "--output",
            kit / "public",
        )
    )
    require(
        dist["commit"] == commit and dist["version"] == VERSION,
        "공개 설치 자료가 지정 판본과 다릅니다.",
    )
    wheel = kit / "public" / f"project_chiron-{VERSION}-py3-none-any.whl"
    bundle = kit / "public" / f"project-chiron-v{VERSION}.zip"
    manifest = json.loads(
        run(
            sys.executable,
            "scripts/verify_release.py",
            bundle,
            "--sha256",
            dist["files"][bundle.name]["sha256"],
        )
    )
    require(
        manifest["git_commit"] == commit and manifest["distribution"] == "public-synthetic",
        "설치 ZIP의 원본 또는 공개 범위가 다릅니다.",
    )

    source = kit / f"project-chiron-{VERSION}-source.zip"
    run(
        "git",
        "archive",
        "--format=zip",
        f"--prefix=project-chiron-{VERSION}/",
        f"--output={source}",
        commit,
    )
    with ZipFile(source) as archive:
        require(
            archive.comment.decode() == commit and archive.testzip() is None, "소스 ZIP 검증 실패"
        )

    clients = kit / "client-packages"
    records = json.loads(run(sys.executable, "scripts/build_plugins.py", "--output", clients))
    require(
        len(records) == len(CLIENTS) and {r["target"] for r in records} == CLIENTS,
        "클라이언트 패키지 종류와 개수가 다릅니다.",
    )
    expected = {r["file"] for r in records}
    require(set(inventory(clients)) == expected, "클라이언트 출력 목록이 다릅니다.")
    sbom = kit / "release-sbom.cdx.json"
    with ZipFile(bundle) as archive:
        prefix = "project-chiron/dist/plugins/"
        embedded = [
            n.removeprefix(prefix)
            for n in archive.namelist()
            if n.startswith(prefix) and not n.endswith("/")
        ]
        require(
            len(embedded) == len(expected) and set(embedded) == expected,
            "ZIP의 클라이언트 목록이 다릅니다.",
        )
        for row in records:
            item = clients / row["file"]
            require(
                sha(item) == row["sha256"]
                and item.read_bytes() == archive.read(prefix + item.name),
                "클라이언트 파일과 설치 ZIP의 지문이 다릅니다.",
            )
        require(
            wheel.read_bytes() == archive.read("project-chiron/dist/" + wheel.name),
            "별도 wheel과 설치 ZIP에 담은 wheel이 다릅니다.",
        )
        sbom.write_bytes(archive.read("project-chiron/configs/release-sbom.cdx.json"))

    runtime = kit / f"runtime-{LABEL}.cdx.json"
    run(
        sys.executable,
        "scripts/build_sbom.py",
        "--wheelhouse",
        f"{LABEL}={house}",
        "--output",
        runtime,
    )
    runtime.write_bytes(runtime.read_bytes().replace(b"\r\n", b"\n"))
    compare_release_sbom(json.loads(sbom.read_bytes()), json.loads(runtime.read_bytes()))
    require(
        json.loads(sbom.read_bytes())["metadata"]["component"]["version"] == VERSION,
        "내장 SBOM의 제품 버전이 다릅니다.",
    )
    inputs = {
        "published_v040_zip_sha256": V040,
        "wheelhouse_lock_sha256": sha(house / "requirements.lock"),
    }
    if extras is not None:
        reference = tree / "verification/copilot-040/dependencies"
        optional = work / "optional"
        run(
            sys.executable,
            "scripts/copilot_sbom.py",
            "--wheelhouse",
            extras,
            "--replay-snapshot",
            reference / "public-index.json",
            "--output",
            optional,
        )
        lock = reference / f"{LABEL}.lock"
        require(
            (optional / lock.name).read_bytes() == lock.read_bytes(),
            "선택 의존성 잠금 목록 지문 불일치",
        )
        bill = json.loads((optional / "optional.cdx.json").read_bytes())
        require(
            bill["metadata"]["component"]["version"] == VERSION and len(bill["components"]) == 9,
            "선택 SBOM 제품 판본 또는 의존성 수가 다릅니다.",
        )
        shutil.copyfile(optional / "optional.cdx.json", kit / "application-extras-sbom.cdx.json")
        inputs.update(
            optional_index_sha256=sha(reference / "public-index.json"),
            optional_lock_sha256=sha(lock),
        )

    identity = {
        "product": commit,
        "version": VERSION,
        "published_tag": "v0.4.0",
        "public_installer": dist["files"],
        "client_packages": len(records),
        "offline_target": LABEL,
        "source_archive_commit": commit,
        "inputs": inputs,
        "optional_sbom": extras is not None,
    }
    (kit / "identity.json").write_bytes(
        (json.dumps(identity, ensure_ascii=False, indent=2) + "\n").encode()
    )
    sums = "".join(f"{digest}  {name}\n" for name, digest in inventory(kit).items())
    (kit / "SHA256SUMS").write_bytes(sums.encode())
    return kit


def verify(commit, baseline, extras, output):
    require(sha(baseline) == V040, "공개 v0.4.0 설치 ZIP 지문 불일치")
    output.mkdir(parents=True, exist_ok=True)
    destination = output / commit
    require(not destination.exists(), "기존 후보 키트를 보존하려면 새 출력 위치를 지정하세요.")
    with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
        first = build(Path(one), commit, baseline, extras)
        second = build(Path(two), commit, baseline, extras)
        files = inventory(first)
        require(files == inventory(second), "두 빌드의 파일 목록 또는 SHA-256이 다릅니다.")
        with tempfile.TemporaryDirectory(dir=output) as stage:
            stored = Path(stage) / "kit"
            shutil.copytree(first, stored)
            require(inventory(stored) == files, "복사한 키트의 지문이 다릅니다.")
            stored.rename(destination)
    return {
        "product": commit,
        "identical_files": len(files),
        "sha256sums_sha256": files["SHA256SUMS"],
        "files": files,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument(
        "--extras", type=Path, help="선택 SBOM을 만들 macOS arm64 CPython 3.14 wheel 9개"
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = verify(
        args.commit,
        args.baseline.resolve(),
        args.extras.resolve() if args.extras else None,
        args.output.resolve(),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
