"""Check maintained documentation against machine-readable CHIRON code and evidence."""

import ast
import hashlib
import json
import re
import tomllib
from collections import Counter
from urllib.parse import unquote, urlsplit

if __package__:
    from .build_plugins import validate_source
else:
    from build_plugins import validate_source

BEGIN = "<!-- chiron:verified-state:start -->"
END = "<!-- chiron:verified-state:end -->"
ENGINE = re.compile(r"^\| (M\d\d) [^|]*\| ([^|]+) \|", re.MULTILINE)


def tree(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def entry_exists(root, target):
    filename, name = target.split(":")
    path = (root / filename).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return False
    node = tree(path)
    for part in name.split("."):
        node = next((child for child in node.body if getattr(child, "name", None) == part), None)
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return False
    return True


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


def schema_references(root, paths):
    counts = Counter()
    errors = []
    for path in paths:
        schema = json_file(path)
        pending = [schema]
        while pending:
            node = pending.pop()
            if isinstance(node, list):
                pending.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            pending.extend(node.values())
            if "$ref" not in node:
                continue
            ref = urlsplit(node["$ref"])
            if ref.netloc or ref.scheme:
                counts["external_inventory_only"] += 1
                continue
            counts["local"] += 1
            try:
                document = schema
                if ref.path:
                    target = (path.parent / unquote(ref.path)).resolve()
                    if not target.is_relative_to(root):
                        raise ValueError("outside repository")
                    document = json_file(target)
                pointer = unquote(ref.fragment)
                if pointer:
                    if not pointer.startswith("/"):
                        raise ValueError("expected a JSON pointer")
                    for key in pointer[1:].split("/"):
                        key = key.replace("~1", "/").replace("~0", "~")
                        if isinstance(document, list):
                            if not re.fullmatch(r"0|[1-9][0-9]*", key):
                                raise ValueError("invalid array index")
                            document = document[int(key)]
                        else:
                            document = document[key]
                if not isinstance(document, (dict, bool)):
                    raise ValueError("target is not a schema")
            except (OSError, TypeError, KeyError, IndexError, ValueError) as exc:
                errors.append(f"{path.relative_to(root)} unresolved $ref {node['$ref']}: {exc}")
    return dict(counts), errors


def engine_audit(root, contract):
    entries = contract["engine_entry_points"]
    rows = ENGINE.findall((root / contract["engine_audit"]).read_text(encoding="utf-8"))
    ids = [row[0] for row in rows]
    expected = {f"M{i:02}" for i in range(1, 18)}
    if set(ids) != expected or len(ids) != len(expected) or set(entries) != expected:
        raise ValueError("M01–M17 audit rows and entry point IDs must each occur once")
    allowed = {"구현 완료", "부분 구현", "미구현", "미검증"}
    for key, status in rows:
        if status.strip() not in allowed:
            raise ValueError(f"{key} has an unrecognized audit status")
        if status.strip() != "미구현" and not entry_exists(root, entries[key]):
            raise ValueError(f"{key} entry point unavailable: {entries[key]}")
    return {key: status.strip() for key, status in rows}


def rendered_status(root, contract):
    evidence = root / contract["evidence"]
    released = json_file(root / contract["publication"])
    device = json_file(evidence / "mac-device.json")
    client = json_file(evidence / "codex.json")
    releases = json_file(evidence / "distribution.json")["kits"]
    replay_dir = root / contract["development_deadline_evidence"]
    replay = json_file(replay_dir / "inha-development-replay.json")
    replay_version = json_file(replay_dir / "mac-device.json")["stages"]["install"]["version"]
    stages = device["stages"]
    product = device["commit"]
    tested_version = stages["install"]["version"]
    code_version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    release_target = contract.get("release_target", released["tag"])
    if release_target not in {released["tag"], f"v{code_version}"}:
        raise ValueError("Installation target must match the source version or published release")
    validate_source(root, code_version)
    package_declaration = next(
        n.value
        for n in tree(root / "src/chiron/__init__.py").body
        if isinstance(n, ast.Assign)
        and any(getattr(t, "id", "") == "__version__" for t in n.targets)
    )
    if ast.literal_eval(package_declaration) != code_version:
        raise ValueError("Python runtime version differs from pyproject.toml")
    if (
        json_file(root / "configs/release-sbom.cdx.json")["metadata"]["component"]["version"]
        != code_version
    ):
        raise ValueError("SBOM component version differs from pyproject.toml")
    if not re.fullmatch("[0-9a-f]{40}", product) or client["commit"] != product:
        raise ValueError("device and native client receipts refer to different revisions")
    for kit in releases.values():
        if (kit["git_commit"], kit["version"]) != (product, tested_version):
            raise ValueError("distribution and device refer to different products")

    registration = tree(root / "src/chiron/integrations/public_api.py")
    # Read the production declaration without starting the SDK, creating a DB or editing client configuration.
    declaration = next(
        n.value
        for n in registration.body
        if isinstance(n, ast.Assign)
        and any(getattr(t, "id", "") == "PUBLIC_TOOLS" for t in n.targets)
    )
    public = sorted(ast.literal_eval(declaration.args[0]))
    registered = {
        n.name
        for n in ast.walk(registration)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(isinstance(d, ast.Name) and d.id == "public" for d in n.decorator_list)
    }
    if set(public) != registered:
        raise ValueError("a declared public MCP tool has no decorated entry point")
    stdio, http = (sorted(stages[k]["called_tools"]) for k in ("stdio", "http"))
    if stdio != http or (code_version == tested_version and stdio != public):
        raise ValueError("measured public MCP tool names disagree with the contract")

    tests = stages["regression_suite"]
    calendar = replay["deadline"]
    level = replay["protocol"]["fields_by_status"]["deadline_at"]
    identity_file = "benchmarks/compatibility/public_identity_218.json"
    identity = root / identity_file
    if hashlib.sha256(identity.read_bytes()).hexdigest() != device["inputs"][identity_file]:
        raise ValueError("public ID and URL fixture differs from the device run input")
    identities = json_file(identity)
    fingerprint = hashlib.sha256(
        "".join(f"{row[0]}\t{row[1]}\n" for row in identities).encode()
    ).hexdigest()
    sample = stages["sample"]
    if fingerprint != sample["id_url_sha256"] or len(identities) != sample["records"]:
        raise ValueError("restored public IDs and URLs disagree with the benchmark")
    if tests["ran"] != tests["passed"] + tests["skipped"] + len(tests["failures"]):
        raise ValueError("inconsistent regression counts")
    for stage in ("sample", "stdio", "http", "install", "regression_suite"):
        if stages[stage]["status"] != "PASSED":
            raise ValueError(f"{stage} is unavailable as a passing product baseline")
    models = engine_audit(root, contract)
    receipt_path = "../" + contract["evidence"]
    current = [
        BEGIN,
        "## 검증 기록에서 읽은 현재 상태",
        "",
        "| 항목 | 관측값 |",
        "|---|---|",
        f"| 현재 소스 패키지 | `{code_version}` |",
        f"| 공개 알파 설치 대상 | `{release_target}` |",
        f"| 게시를 확인한 릴리스 | [{released['tag']}]({released['release_url']}) |",
        f"| v{tested_version} 기기 시험에 사용한 제품 | `{tested_version}`, `{product}` |",
        f"| v{tested_version} Mac 회귀 시험 | {tests['ran']}개 중 {tests['passed']}개 통과, {tests['skipped']}개 생략, 실패 {len(tests['failures'])}개 |",
        f"| v{tested_version}에서 복원한 공고 | ID와 대표 URL {stages['sample']['records']}쌍 |",
        f"| v{tested_version} stdio와 Streamable HTTP | 공개 도구 {len(stdio)}개. {', '.join(f'`{tool}`' for tool in stdio)} |",
        f"| v{tested_version} Mac Codex | L3 {client['l3']['status']}, L4 {client['l4']['status']} |",
        f"| 인하대 장학 개발 자료 (`{replay_version}` 재생) | 게시일 포함 마감 {calendar['candidate']['uncontested']}/{calendar['candidate']['applicable']}, "
        f"VERIFIED {level['VERIFIED']}건, PARTIAL {level['PARTIAL']}건. 본문만으로 {calendar['body_only']['uncontested']}/{calendar['body_only']['applicable']} |",
        "| M01~M17 명세 전체의 판정 | "
        + ", ".join(f"{k} {v}개" for k, v in sorted(Counter(models.values()).items()))
        + " |",
        "",
        f"[Mac 실측]({receipt_path}/mac-device.json), [Codex]({receipt_path}/codex.json), "
        f"[인하대 재생](../{contract['development_deadline_evidence']}/inha-development-replay.json), "
        f"[배포 파일 지문]({receipt_path}/distribution.json)",
        END,
    ]
    return "\n".join(current), {
        "package": code_version,
        "tested_product": product,
        "tested_version": tested_version,
        "published_tag": released["tag"],
        "release_target": release_target,
        "public_tools": public,
        "engines": models,
        "regression": {key: tests[key] for key in ("ran", "passed", "skipped", "failures")},
        "public_identity": {key: sample[key] for key in ("records", "id_url_sha256")},
        "native_codex": {key: client[key]["status"] for key in ("l3", "l4")},
        "development_deadline": {
            "version": replay_version,
            "body_only": calendar["body_only"],
            "with_posted_date": calendar["candidate"],
            "verification_levels": level,
        },
    }


def sync_block(previous, generated):
    if previous.count(BEGIN) != 1 or previous.count(END) != 1:
        raise ValueError("expected a single marked state table")
    before, rest = previous.split(BEGIN)
    _, after = rest.split(END)
    return before + generated + after


def inspect_contract(root, files, *, write_status=False):
    errors = []
    try:
        contract = json_file(root / "docs/verification-sources.json")
        block, summary = rendered_status(root, contract)
        state_path = root / "docs/CURRENT_STATE.md"
        old = state_path.read_text(encoding="utf-8")
        expected = sync_block(old, block)
        if expected != old:
            if write_status:
                state_path.write_text(expected, encoding="utf-8")
            else:
                errors.append(
                    "docs/CURRENT_STATE.md: stale verified state; run --write-status and review the diff"
                )
    except (KeyError, SyntaxError, ValueError, TypeError, OSError, StopIteration) as exc:
        summary = {}
        errors.append(f"current documentation contract: {type(exc).__name__} {exc}")
    schemas = [p for p in files if p.name.endswith(".schema.json")]
    try:
        refs, ref_errors = schema_references(root, schemas)
        errors.extend(ref_errors)
    except (ValueError, TypeError, OSError) as exc:
        refs = {}
        errors.append(f"invalid JSON schema: {exc}")
    summary["schema_files"] = [p.relative_to(root).as_posix() for p in schemas]
    summary["schema_references"] = refs
    return summary, errors
