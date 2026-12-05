"""Observe a fixed local-first panel on an archived commit without loading reference answers."""

import argparse
import hashlib
import io
import json
import platform
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "benchmarks/evaluation"))
from paired import fingerprint  # noqa: E402

ACTION_GROUPS = {
    "custodian": ("external", None),
    "external_builder": ("external", None),
    "response_contracts": ("synthetic_builder", "builder contract"),
    "reject_private": ("synthetic_builder", "builder contract"),
    "repeat_clean": ("synthetic_operator", "advisory review"),
    "replace_clean": ("synthetic_operator", "advisory review"),
    "advisory_affected": ("synthetic_operator", "advisory review"),
    "withdraw_after_affected": ("synthetic_operator", "advisory review"),
}


def panel_actions(inputs):
    cases = inputs.get("cases")
    if not isinstance(cases, dict) or not cases:
        raise ValueError("Expected a nonempty case mapping")
    actions = {}
    for key, item in cases.items():
        action = item.get("action") if isinstance(item, dict) else None
        if not isinstance(action, str) or action not in ACTION_GROUPS:
            raise ValueError("Unknown observation action")
        scope, algorithm = ACTION_GROUPS[action]
        if item.get("scope") != scope or item.get("algorithm", algorithm) != algorithm:
            raise ValueError("Case classification differs from the registered action")
        actions[key] = action
    return actions


def observe(root, folder, inputs):
    actions = panel_actions(inputs)
    sys.path.insert(0, str(root / "src"))
    from chiron import __version__
    from chiron.core import ChironError, Health, Scan, Source
    from chiron.integrations.builder import CONTRACT, BuilderAdapter
    from chiron.opportunities import OpportunityStore
    from chiron.skill_monitor import monitor_skills
    from chiron.skill_registry import inspect_skill

    try:
        from chiron.skill_advisories import apply_report
    except ModuleNotFoundError as exc:
        if exc.name != "chiron.skill_advisories":
            raise
        apply_report = None

    catalog = root / "configs/skill_registry.json"
    report = json.loads((HERE.parent / "technology/pypa-review.json").read_bytes())

    def apply(db, revision, previous, outcome=None):
        if apply_report is None:
            return
        data = report
        if outcome:
            data = dict(
                report,
                revision=revision,
                packages=[
                    {
                        "name": "pypdf",
                        "version": "7.2.0",
                        "directory_present": True,
                        "records": {"PYSEC-2099-1": outcome},
                    }
                ],
            )
        apply_report(catalog, db, "pypdf", data, previous)

    def observation(action, directory):
        if action in {"custodian", "external_builder"}:
            return {"status": "not_run", "reason": action}
        if action in {"response_contracts", "reject_private"}:
            adapter = BuilderAdapter(directory)
            if action == "response_contracts":
                value = sum(
                    row.get("response_schema", {})
                    .get("properties", {})
                    .get("operation", {})
                    .get("const")
                    == row["name"]
                    for row in adapter.contract()["operations"]
                )
            else:
                try:
                    adapter.call(
                        {"contract": CONTRACT, "operation": "get_profile", "arguments": {}}
                    )
                except ChironError as exc:
                    value = exc.code
                else:
                    value = "ACCEPTED"
        else:
            store = OpportunityStore(directory)
            source = Source("panel", "합성", "external", "https://example.org/board", "board-rule")
            store.apply(
                [
                    Scan(
                        source,
                        Health.PARTIAL,
                        "2026-12-01T00:00:00+00:00",
                        failure_code="ATTACHMENT_FAILED",
                        mode="fixture",
                    )
                ]
            )
            revision = report["revision"]
            apply(store.db, revision, None)
            if action in {"repeat_clean", "replace_clean"}:
                monitor_skills(catalog, store.db, mode="fixture")
                if action == "replace_clean":
                    apply(store.db, "c" * 40, revision, "OUTSIDE_RANGES")
                else:
                    apply(store.db, revision, None)
                value = monitor_skills(catalog, store.db, mode="fixture")["evaluations_started"]
            else:
                apply(store.db, "a" * 40, revision, "AFFECTED")
                if action == "withdraw_after_affected":
                    apply(store.db, "b" * 40, "a" * 40, "WITHDRAWN")
                value = inspect_skill(catalog, "pypdf", db=store.db)["state"]
        return {"status": "observed", "value": value}

    return __version__, {
        key: observation(action, folder / str(index))
        for index, (key, action) in enumerate(actions.items())
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    parser.add_argument("--inputs", type=Path, default=HERE / "inputs.json")
    opts = parser.parse_args()
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", opts.revision + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    files = ["src", "configs"]
    tree = subprocess.check_output(
        ["git", "rev-parse", commit + ":src"], cwd=ROOT, text=True
    ).strip()
    archive = subprocess.check_output(["git", "archive", commit, *files], cwd=ROOT)
    inputs = json.loads(opts.inputs.read_bytes())
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        with tarfile.open(fileobj=io.BytesIO(archive)) as source:
            source.extractall(folder / "repo", filter="data")
        start = time.monotonic()
        version, cases = observe(folder / "repo", folder / "study", inputs)
        elapsed = time.monotonic() - start
    peak_parent_rss_bytes = None
    if sys.platform != "win32":
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak_parent_rss_bytes = rss if sys.platform == "darwin" else rss * 1024
    print(
        json.dumps(
            {
                "product_commit": commit,
                "version": version,
                "algorithm_src_tree": tree,
                "inputs_sha256": fingerprint(inputs),
                "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "model_mode": "none",
                "settings": {
                    "probe": "pypdf@7.2.0",
                    "monitor": "fixture",
                    "advisories_sha256": hashlib.sha256(
                        (HERE.parent / "technology/pypa-review.json").read_bytes()
                    ).hexdigest(),
                },
                "environment": [
                    platform.system(),
                    platform.release(),
                    platform.machine(),
                    platform.python_version(),
                ],
                "elapsed_seconds": elapsed,
                "peak_parent_rss_bytes": peak_parent_rss_bytes,
                "api_calls": 0,
                "api_cost": 0,
                "cases": cases,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
