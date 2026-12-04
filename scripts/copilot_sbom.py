"""Record or replay the two Application Copilot optional dependency graphs from actual wheels."""

import argparse
import email
import hashlib
import json
import platform
import subprocess
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

try:
    from packaging.markers import default_environment
    from packaging.requirements import Requirement
    from packaging.tags import sys_tags
    from packaging.utils import canonicalize_name, parse_wheel_filename
except ImportError:  # Verification environments with only pip installed.
    from pip._vendor.packaging.markers import default_environment
    from pip._vendor.packaging.requirements import Requirement
    from pip._vendor.packaging.tags import sys_tags
    from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename

from prepare_wheelhouse import sha256, wheel_info

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ("application-browser", "application-documents")
SCHEMA_TAG = "55343ba19dee1785acf1ce9191540d5fd7b590db"
OSV = "https://api.osv.dev/v1/querybatch"


def dump(path, data):
    path.write_text(
        json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf8"
    )


def curl_json(url, body=None):
    cmd = [
        "curl",
        "--fail",
        "--silent",
        "--show-error",
        "--max-time",
        "40",
        "--retry",
        "1",
        "--proto",
        "=https",
    ]
    if body is not None:
        cmd.extend(["--header", "Content-Type: application/json", "--data-binary", "@-"])
    response = subprocess.run(
        [*cmd, url],
        input=json.dumps(body) if body is not None else None,
        text=True,
        check=True,
        capture_output=True,
    )
    return json.loads(response.stdout)


def public_release(row):
    name, (version, path) = row
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    release = curl_json(url)
    (wheel,) = [item for item in release["urls"] if item["filename"] == path.name]
    remote = urlsplit(wheel["url"])
    if (
        wheel["packagetype"] != "bdist_wheel"
        or wheel["yanked"]
        or remote.scheme != "https"
        or remote.hostname != "files.pythonhosted.org"
    ):
        raise ValueError(f"PyPI did not provide an available wheel for {name}")
    return {
        "name": name,
        "version": version,
        "filename": path.name,
        "pypi": url,
        "url": wheel["url"],
        "size": wheel["size"],
        "sha256": wheel["digests"]["sha256"],
        "pypi_vulnerability_ids": sorted(v["id"] for v in release["vulnerabilities"]),
    }


def online_snapshot(items):
    with ThreadPoolExecutor(max_workers=4) as pool:
        releases = list(pool.map(public_release, sorted(items.items())))
    query = {
        "queries": [
            {"package": {"ecosystem": "PyPI", "name": r["name"]}, "version": r["version"]}
            for r in releases
        ]
    }
    response = curl_json(OSV, query)
    for result, row in zip(response["results"], releases, strict=True):
        if result.get("next_page_token"):
            raise ValueError(f"Incomplete paginated advisory result for {row['name']}")
    return {
        "observed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": default_environment(),
        "target": f"{platform.system()}-{platform.machine()}-CPython-{platform.python_version()}",
        "wheels": releases,
        "osv": {"endpoint": OSV, "request": query, "response": response},
    }


def metadata(path):
    with ZipFile(path) as z:
        (meta,) = [n for n in z.namelist() if n.endswith(".dist-info/METADATA")]
        message = email.message_from_bytes(z.read(meta))
        names = [
            info.filename
            for info in z.infolist()
            if not info.is_dir()
            and (
                ".dist-info/licenses/" in info.filename
                or any(
                    word in Path(info.filename).name.lower()
                    for word in ("license", "thirdpartynotice")
                )
            )
        ]
        notices = {n: hashlib.sha256(z.read(n)).hexdigest() for n in sorted(names)}
    license_expression = message.get("License-Expression")
    lic = (
        {"expression": license_expression}
        if license_expression
        else {"license": {"name": message["License"]}}
    )
    if not notices or not (license_expression or message["License"]):
        raise ValueError(f"Missing licensing metadata in {path.name}")
    return message, lic, notices


def purl(name, version):
    return f"pkg:pypi/{name}@{version}"


def archives(directory):
    slots = {}
    compatible = set(sys_tags())
    for path in sorted(directory.glob("*.whl")):
        name, version = wheel_info(path)
        if name in slots or not parse_wheel_filename(path.name)[3] & compatible:
            raise ValueError(f"Duplicate or incompatible native wheel: {path.name}")
        slots[name] = (version, path)
    if not slots:
        raise ValueError("No wheel archive supplied")
    return slots


def graph(project, items, snapshot):
    env = snapshot["environment"] | {"extra": ""}
    roots = {profile: set() for profile in PROFILES}
    edges, licenses, notices = {}, {}, {}
    for name, (_, path) in items.items():
        message, licenses[name], notices[name] = metadata(path)
        edges[name] = set()
        for text in message.get_all("Requires-Dist", []):
            req = Requirement(text)
            if req.marker and not req.marker.evaluate(env):
                continue
            child = canonicalize_name(req.name)
            if req.extras or child not in items or items[child][0] not in req.specifier:
                raise ValueError(f"Unsatisfied optional wheel dependency {name}: {req}")
            edges[name].add(child)
    membership = {name: set() for name in items}
    for profile, direct in roots.items():
        for entry in project["optional-dependencies"][profile]:
            req = Requirement(entry)
            name = canonicalize_name(req.name)
            if name not in items or str(req.specifier) != "==" + items[name][0]:
                raise ValueError(f"Direct dependency differs from pyproject: {entry}")
            direct.add(name)
        pending = list(direct)
        while pending:
            name = pending.pop()
            if profile not in membership[name]:
                membership[name].add(profile)
                pending.extend(edges[name])
    if not all(membership.values()):
        raise ValueError("Wheelhouse contains packages outside both optional closures")
    return roots, edges, membership, licenses, notices


def outputs(project, items, snapshot, directory):
    roots, edges, membership, licenses, notices = graph(project, items, snapshot)
    origin = {r["name"]: r for r in snapshot["wheels"]}
    if origin.keys() != items.keys():
        raise ValueError("Snapshot and wheelhouse disagree")
    by_name = {n: purl(n, v) for n, (v, _) in items.items()}
    app = purl(project["name"], project["version"])
    direct = set.union(*roots.values())
    deps = [{"ref": app, "dependsOn": sorted(by_name[n] for n in direct)}]
    components = []
    locks = []
    for name, (version, path) in sorted(items.items()):
        row = origin[name]
        digest = sha256(path)
        if (version, path.name, path.stat().st_size, digest) != (
            row["version"],
            row["filename"],
            row["size"],
            row["sha256"],
        ):
            raise ValueError(f"Local wheel differs from public release snapshot: {name}")
        artifact = {
            "type": "distribution",
            "url": row["url"],
            "comment": path.name,
            "hashes": [{"alg": "SHA-256", "content": digest}],
        }
        components.append(
            {
                "type": "library",
                "name": name,
                "version": version,
                "bom-ref": by_name[name],
                "purl": by_name[name],
                "hashes": artifact["hashes"],
                "licenses": [licenses[name]],
                "externalReferences": [artifact],
                "properties": [
                    {
                        "name": "chiron:optional-profiles",
                        "value": ",".join(sorted(membership[name])),
                    }
                ],
            }
        )
        deps.append({"ref": by_name[name], "dependsOn": sorted(by_name[n] for n in edges[name])})
        locks.append(f"{name}=={version} --hash=sha256:{digest}")
    bill = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": project["name"],
                "version": project["version"],
                "bom-ref": app,
            },
            "properties": [
                {"name": "chiron:target", "value": snapshot["target"]},
                {
                    "name": "chiron:scope",
                    "value": "application-documents and application-browser Python wheels",
                },
            ],
        },
        "components": components,
        "dependencies": deps,
    }
    dump(directory / "optional.cdx.json", bill)
    dump(directory / "wheel-notices.json", notices)
    (directory / "macos-arm64-cp314.lock").write_text("\n".join(locks) + "\n", encoding="utf8")
    return bill


def validate(directory, schema_repo, bill):
    from jsonschema import Draft7Validator
    from referencing import Registry, Resource

    if (
        subprocess.check_output(
            ["git", "-C", str(schema_repo), "rev-parse", "HEAD"], text=True
        ).strip()
        != SCHEMA_TAG
    ):
        raise ValueError("Check out the CycloneDX 1.6 schema tag")
    registry = Registry()
    hashes = {}
    for name in ("spdx.schema.json", "jsf-0.82.schema.json", "bom-1.6.schema.json"):
        path = schema_repo / "schema" / name
        expected = subprocess.check_output(
            ["git", "-C", str(schema_repo), "show", f"{SCHEMA_TAG}:schema/{name}"]
        )
        if expected != path.read_bytes():
            raise ValueError(f"Schema differs from tagged content: {name}")
        spec = json.loads(expected)
        hashes[name] = hashlib.sha256(expected).hexdigest()
        registry = registry.with_resource(spec["$id"], Resource.from_contents(spec))
    Draft7Validator(spec, registry=registry).validate(bill)
    dump(
        directory / "schema-validation.json",
        {
            "specification": "https://github.com/CycloneDX/specification",
            "revision": SCHEMA_TAG,
            "schema_sha256": hashes,
            "instance_sha256": sha256(directory / "optional.cdx.json"),
            "validation_errors": 0,
        },
    )


def browser_receipt(items, executable, node, directory):
    with ZipFile(items["playwright"][1]) as archive:
        descriptors = json.loads(archive.read("playwright/driver/package/browsers.json"))
        (headless,) = [d for d in descriptors["browsers"] if d["name"] == "chromium-headless-shell"]
        with archive.open("playwright/driver/node") as stream:
            bundled = hashlib.file_digest(stream, "sha256").hexdigest()
    if sha256(node) != bundled:
        raise ValueError("Local Node binary differs from the measured Playwright wheel")
    browser_output = subprocess.check_output([str(executable), "--version"], text=True).strip()
    if browser_output.split()[-1] != headless["browserVersion"]:
        raise ValueError("Browser binary and Playwright descriptor disagree")
    dump(
        directory / "browser-runtime.json",
        {
            "playwright": items["playwright"][0],
            "node_in_wheel": {
                "path": "playwright/driver/node",
                "version": subprocess.check_output([str(node), "--version"], text=True).strip(),
                "sha256": bundled,
            },
            "external_browser": {
                "name": headless["name"],
                "revision": headless["revision"],
                "version": headless["browserVersion"],
                "version_output": browser_output,
                "executable_sha256": sha256(executable),
                "scope": "local executable only; browser distribution was installed separately",
            },
        },
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--wheelhouse", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--replay-snapshot", type=Path)
    cli.add_argument("--schema-repo", type=Path)
    cli.add_argument("--browser-executable", type=Path)
    cli.add_argument("--node-executable", type=Path)
    args = cli.parse_args()
    if bool(args.browser_executable) != bool(args.node_executable):
        cli.error("Pass both browser runtime paths")
    if (
        platform.system() != "Darwin"
        or platform.machine() != "arm64"
        or platform.python_version_tuple()[:2] != ("3", "14")
    ):
        cli.error("The lock targets macOS arm64 CPython 3.14")
    args.output.mkdir(exist_ok=True, parents=True)
    items = archives(args.wheelhouse)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    snapshot = (
        json.loads(args.replay_snapshot.read_bytes())
        if args.replay_snapshot
        else online_snapshot(items)
    )
    bill = outputs(project, items, snapshot, args.output)
    dump(args.output / "public-index.json", snapshot)
    if args.schema_repo:
        validate(args.output, args.schema_repo, bill)
    if args.browser_executable:
        browser_receipt(items, args.browser_executable, args.node_executable, args.output)
    advisories = [v for r in snapshot["osv"]["response"]["results"] for v in r.get("vulns", [])]
    if advisories or any(row["pypi_vulnerability_ids"] for row in snapshot["wheels"]):
        raise SystemExit("Known advisory reported; inspect public-index.json before release")


if __name__ == "__main__":
    main()
