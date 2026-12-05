"""제품 커밋과 공개 v0.4.0 ZIP에서 미게시 후보를 두 번 빌드해 서로 대조한다."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "verification/copilot-040/rc1-packaging"))
from build_candidate import LABEL, compare_release_sbom, emit, freeze, require, sha  # noqa: E402

VERSION = "0.4.1rc1"
V040 = "48afe7629ca176fc3a0d6c5fd8c0f2b2ce9f0de3b0a54864bb0b95e9a56b75b4"


def build(work, commit, baseline, extras, output):
    tree = freeze(work, commit, VERSION)

    def run(*args):
        return subprocess.check_output([str(x) for x in args], cwd=tree)

    require(sha(baseline) == V040, "공개 v0.4.0 설치 ZIP 지문 불일치")
    house = work / LABEL
    house.mkdir()
    with ZipFile(baseline) as archive:
        prefix = "project-chiron/wheelhouses/" + LABEL + "/"
        for member in archive.namelist():
            if member.startswith(prefix) and not member.endswith("/"):
                name = member.removeprefix(prefix)
                require(Path(name).name == name, "wheelhouse 내부 파일 경로 오류")
                (house / name).write_bytes(archive.read(member))
    kit = work / "kit"
    kit.mkdir()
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
            archive.comment.decode() == commit and archive.testzip() is None, "소스 ZIP 검증 오류"
        )
    command = (
        sys.executable,
        "scripts/build_distribution.py",
        "--public",
        "--revision",
        commit,
        "--wheelhouse",
        f"{LABEL}={house}",
        "--output",
    )
    first = json.loads(run(*command, kit / "public"))
    require(first == json.loads(run(*command, work / "rebuilt")), "두 설치본의 해시 불일치")
    wheel = next((kit / "public").glob("*.whl"))
    bundle = next((kit / "public").glob("*.zip"))
    manifest = json.loads(
        run(
            sys.executable,
            "scripts/verify_release.py",
            bundle,
            "--sha256",
            first["files"][bundle.name]["sha256"],
        )
    )
    require(
        manifest["git_commit"] == commit and manifest["distribution"] == "public-synthetic",
        "설치 ZIP의 판본 또는 범위 불일치",
    )
    clients = kit / "client-packages"
    json.loads(run(sys.executable, "scripts/build_plugins.py", "--output", clients))
    with ZipFile(bundle) as archive:
        for path in (wheel, *clients.iterdir()):
            name = "project-chiron/dist/" + ("" if path == wheel else "plugins/") + path.name
            require(archive.read(name) == path.read_bytes(), "설치본에 내장된 파일 불일치")
        sbom = kit / "release-sbom.cdx.json"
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
    compare_release_sbom(json.loads(sbom.read_bytes()), json.loads(runtime.read_bytes()))
    opt = work / "optional"
    ref = tree / "verification/copilot-040/dependencies/public-index.json"
    run(
        sys.executable,
        "scripts/copilot_sbom.py",
        "--wheelhouse",
        extras,
        "--replay-snapshot",
        ref,
        "--output",
        opt,
    )
    shutil.copyfile(opt / "optional.cdx.json", kit / "application-extras-sbom.cdx.json")
    files = sorted(path for path in kit.rglob("*") if path.is_file())
    checks = "".join(f"{sha(path)}  {path.relative_to(kit).as_posix()}\n" for path in files)
    (kit / "SHA256SUMS").write_text(checks, encoding="utf8")
    result = {
        "product": commit,
        "version": VERSION,
        "published_tag": "v0.4.0",
        "public_installer": first["files"],
        "client_packages": len(list(clients.iterdir())),
        "source_archive_commit": commit,
        "offline_target": LABEL,
        "repeat_build_byte_identical": True,
        "optional_dependency_metadata": "pinned_index_replay",
        "sha256sums_sha256": hashlib.sha256(checks.encode()).hexdigest(),
        "payload_count": len(files),
    }
    emit(kit / "identity.json", result)
    destination = output / commit
    require(not destination.exists(), "기존 후보 경로는 덮어쓰지 않습니다.")
    # 임시 디렉터리를 대상 디스크에 만들어 최종 경로에는 완성된 키트만 보인다.
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        clone = Path(temporary) / "kit"
        shutil.copytree(kit, clone)
        require(
            all(
                sha(path) == sha(clone / path.relative_to(kit))
                for path in kit.rglob("*")
                if path.is_file()
            ),
            "후보 저장 후 지문 불일치",
        )
        clone.rename(destination)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--commit", required=True)
    for arg in ("baseline", "extras", "output"):
        p.add_argument("--" + arg, required=True, type=Path)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        print(
            json.dumps(
                build(
                    Path(temporary),
                    args.commit,
                    args.baseline.resolve(),
                    args.extras.resolve(),
                    args.output.resolve(),
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
