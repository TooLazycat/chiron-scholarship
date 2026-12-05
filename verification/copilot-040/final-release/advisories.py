"""Query the public OSV API for the exact distributions in the local candidate SBOMs."""

import argparse
import hashlib
import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

URL = "https://api.osv.dev/v1/querybatch"


def report(kit):
    identity = json.loads((kit / "identity.json").read_bytes())
    files = {r["file"]: r["sha256"] for r in identity["files"]}
    inputs = {}
    scopes = {}
    for name in ("runtime-macos-arm64-cp314.cdx.json", "application-extras-sbom.cdx.json"):
        raw = (kit / name).read_bytes()
        fingerprint = hashlib.sha256(raw).hexdigest()
        if fingerprint != files[name]:
            raise ValueError("Unexpected SBOM bytes")
        inputs[name] = fingerprint
        for row in json.loads(raw)["components"]:
            scopes.setdefault((row["name"], row["version"]), []).append(name)
    pairs = sorted(scopes)
    queries = [{"version": v, "package": {"ecosystem": "PyPI", "name": n}} for n, v in pairs]
    body = json.dumps({"queries": queries}, separators=(",", ":")).encode()
    request = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=35) as response:
        if response.status != 200:
            raise ValueError("Incomplete public advisory query")
        raw = response.read()
        server_date = response.headers.get("Date")
    rows = json.loads(raw)["results"]
    results = []
    for (name, version), row in zip(pairs, rows, strict=True):
        if not isinstance(row, dict) or row.keys() - {"vulns"}:
            raise ValueError("Unrecognized OSV response")
        ids = sorted({a["id"] for a in row.get("vulns", [])})
        results.append(
            dict(name=name, version=version, sboms=scopes[name, version], advisories=ids)
        )
    return dict(
        product_commit=identity["git_commit"],
        product_version=identity["version"],
        checked_utc=datetime.now(UTC).isoformat(),
        service=URL,
        server_date=server_date,
        input_sboms=inputs,
        request_sha256=hashlib.sha256(body).hexdigest(),
        response_sha256=hashlib.sha256(raw).hexdigest(),
        unique_packages=len(rows),
        packages_with_advisory=sum(bool(r["advisories"]) for r in results),
        results=results,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kit", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    receipt = report(args.kit)
    with args.output.open("x", encoding="utf-8") as out:
        out.write(json.dumps(receipt, indent=2) + "\n")
    if receipt["packages_with_advisory"]:
        raise SystemExit("Matched advisories require assessment")
