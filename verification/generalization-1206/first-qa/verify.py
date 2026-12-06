"""동결 개발판을 두 번 빌드하고 합성 DB로 오프라인 설치와 복원을 확인한다."""

import argparse
import importlib.util
import json
import os
import tempfile
from pathlib import Path

HISTORY = Path("verification/distribution-041rc2")
VERSION = "0.4.2.dev0"
LOCK = "0d685b10ea2db91581fcfc933f0d6a539201fb31f4fda4ba7e043c7ce52c4255"


def load(path):
    spec = importlib.util.spec_from_file_location("qa_" + path.stem, path.resolve())
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def emit(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("baseline", "wheelhouse", "extras", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--rc2-kit", type=Path, help="원본을 다시 설치할 경우 보존 키트의 루트")
    args = parser.parse_args()
    source = load(Path(__file__).with_name("regression.py"))
    source.verify_source()
    build = load(HISTORY / "build.py")
    life = load(HISTORY / "lifecycle.py")
    if build.VERSION != "0.4.1rc2" or life.RC != build.VERSION:
        raise ValueError("보존 검증기의 기준 판본이 다릅니다.")
    for name in list(os.environ):
        if name.startswith(("CHIRON_", "PIP_")) or name in ("PYTHONHOME", "PYTHONPATH"):
            os.environ.pop(name)
    os.environ.update(
        PIP_NO_INDEX="1",
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        PIP_NO_CACHE_DIR="1",
        PIP_CONFIG_FILE=os.devnull,
        PYTHONDONTWRITEBYTECODE="1",
    )
    output = args.output.resolve()
    if output.is_relative_to(Path.cwd()):
        raise ValueError("결과는 제품 사본 밖에 보관하세요.")
    baseline = args.baseline.resolve(strict=True)
    wheels = args.wheelhouse.resolve(strict=True)
    extras = args.extras.resolve(strict=True)
    if build.sha(baseline) != build.V040 or build.sha(wheels / "requirements.lock") != LOCK:
        raise ValueError("기준 ZIP 또는 의존성 잠금 파일이 다릅니다.")
    inventory = json.loads((HISTORY / "wheelhouse-macos.json").read_bytes())
    for name, digest in inventory["wheel_sha256_by_filename"].items():
        if build.sha(wheels / name) != digest:
            raise ValueError("런타임 wheel 지문 불일치")
    output.mkdir(parents=True, exist_ok=False)

    def install(kit, receipt, report):
        archive = f"public/project-chiron-v{life.RC}.zip"
        wheel = f"public/project_chiron-{life.RC}-py3-none-any.whl"
        request = argparse.Namespace(
            commit=receipt["product"],
            baseline=baseline,
            candidate=kit / archive,
            sha256=receipt["files"][archive],
            lock_sha256=LOCK,
            wheelhouse=wheels,
        )
        with tempfile.TemporaryDirectory(prefix="설치 호환성 ") as temp:
            data = life.exercise(request, Path(temp).resolve())
        if (
            data["status"] != "passed"
            or data["candidate_version"] != life.RC
            or data["candidate_wheel_sha256"] != receipt["files"][wheel]
        ):
            raise ValueError("실제 설치한 판본 또는 wheel 지문이 다릅니다.")
        emit(output / report, data)

    if args.rc2_kit is not None:
        old = json.loads((HISTORY / "build.json").read_bytes())
        kit = args.rc2_kit.resolve(strict=True)
        for name, digest in old["files"].items():
            if build.sha(kit / name) != digest:
                raise ValueError("원본 rc2 보존 파일 지문 불일치")
        install(kit, old, "rc2-recheck.json")

    # 보존 스크립트의 판본 비교값만 이 프로세스에서 새 제품에 맞춘다.
    build.VERSION = life.RC = VERSION
    receipt = build.verify(source.PRODUCT, baseline, extras, output / "builds")
    emit(output / "reproducibility.json", receipt)
    install(output / "builds" / source.PRODUCT, receipt, "lifecycle.json")


if __name__ == "__main__":
    main()
