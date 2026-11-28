"""Exercise concurrent CHIRON public/private I/O and recovery using a new synthetic store."""

import argparse
import json
import math
import os
import platform
import queue
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from chiron.core import Health, Record, Scan, Source  # noqa: E402
from chiron.demo import seed  # noqa: E402
from chiron.service import Chiron  # noqa: E402

ROLES = ("public_read", "public_write", "private_read", "private_write")
PRIVATE_ACTION = "합성 장비 시험 기록을 분류했습니다."
CHILD = """import runpy, sys
from pathlib import Path
runpy.run_path(sys.argv[1])["_recovery_child"](Path(sys.argv[2]), sys.argv[3])
"""


def _recovery_child(directory, mode):
    app = Chiron(directory)
    incomplete = "soak:incomplete"
    if mode == "interrupt":
        with (
            app.public.db.transaction(write=True) as public,
            app.memory.db.transaction(write=True) as private,
        ):
            public.execute("INSERT INTO sources(id, config) VALUES (?, '{}')", (incomplete,))
            private.execute(
                "INSERT INTO experiences(user_id, id, version, fields) "
                "SELECT user_id, ?, 1, '{}' FROM experiences LIMIT 1",
                (incomplete,),
            )
            print("transaction_open", flush=True)
            sys.stdin.readline()
        return
    with app.public.db.transaction() as public, app.memory.db.transaction() as private:
        checks = {
            "transaction_rolled_back": not public.execute(
                "SELECT 1 FROM sources WHERE id=?", (incomplete,)
            ).fetchone(),
            "private_transaction_rolled_back": not private.execute(
                "SELECT 1 FROM experiences WHERE id=?", (incomplete,)
            ).fetchone(),
            "public_integrity": public.execute("PRAGMA quick_check").fetchall()[0][0] == "ok",
            "private_integrity": private.execute("PRAGMA quick_check").fetchall()[0][0] == "ok",
            "foreign_keys_intact": not public.execute("PRAGMA foreign_key_check").fetchone(),
            "private_foreign_keys_intact": not private.execute(
                "PRAGMA foreign_key_check"
            ).fetchone(),
            "committed_public_scans": public.execute(
                "SELECT count(*) FROM scans WHERE source_id=?", ("soak:publisher",)
            ).fetchone()[0],
            "private_experience_version": private.execute(
                "SELECT max(version) FROM experiences"
            ).fetchone()[0],
        }
    checks["original_record_readable"] = bool(
        app.public.search(category="competition", limit=1)["items"]
    )
    print(json.dumps(checks))


def peak_rss():
    if sys.platform != "darwin" and not sys.platform.startswith("linux"):
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def recovery(root):
    command = [sys.executable, "-I", "-B", "-c", CHILD, str(Path(__file__).resolve()), str(root)]
    environment = {
        k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "TMP", "TEMP"}
    }
    started = time.perf_counter()
    with subprocess.Popen(
        [*command, "interrupt"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=environment,
        text=True,
    ) as child:
        ready = queue.Queue()
        threading.Thread(target=lambda: ready.put(child.stdout.readline()), daemon=True).start()
        try:
            if ready.get(timeout=12).strip() != "transaction_open":
                raise RuntimeError("The synthetic child did not enter its transaction")
        finally:
            child.kill()
            child.wait(timeout=8)
    check = subprocess.run(
        [*command, "reopen"],
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    verified = json.loads(check.stdout)
    return {
        "checks": verified,
        "ok": all(verified.values()),
        "terminate_and_reopen_ms": round((time.perf_counter() - started) * 1000, 3),
    }


def latency(samples):
    if not samples:
        return {"n": 0, "p50_ms": None, "p95_ms": None, "p99_ms": None}
    values = sorted(samples)
    return {
        "n": len(values),
        **{
            f"p{percent}_ms": round(values[math.ceil(len(values) * percent / 100) - 1], 3)
            for percent in (50, 95, 99)
        },
    }


def run(seconds=30, interval=0.25):
    if not (0.1 <= seconds <= 86400 and 0.01 <= interval <= 60):
        raise ValueError("Use a duration of 0.1–86400 seconds and a tick of 0.01–60 seconds")
    # Bound storage and work even for the 24-hour run.
    interval = max(interval, seconds / 4096)
    with tempfile.TemporaryDirectory(prefix="chiron-synthetic-soak-") as temp:
        directory = Path(temp)
        app = Chiron(directory)
        seed(app)
        user, other = (app.memory.create_account()["token"] for _ in range(2))
        initial = app.memory.put_experience(
            user, {"title": "합성 프로젝트", "action": PRIVATE_ACTION, "status": "user_confirmed"}
        )
        publisher = Source(
            "soak:publisher",
            "합성 측정",
            "external",
            "https://soak.example.org/list",
            "fixture",
            official=True,
        )
        item = Record(
            "sample",
            "https://soak.example.org/one",
            "부하 시험용 합성 공고",
            ("competition",),
            "https://soak.example.org/one",
        )
        start = datetime.now(UTC)
        barrier = threading.Barrier(len(ROLES) + 1)
        start_rss = peak_rss()
        before_bytes = {
            kind: (directory / f"{kind}.sqlite3").stat().st_size for kind in ("public", "private")
        }

        def exercise(role):
            service = Chiron(directory)
            barrier.wait(timeout=10)
            samples = []
            errors = Counter()
            end = time.monotonic() + seconds
            while time.monotonic() < end and len(samples) + sum(errors.values()) < 4096:
                tick = time.perf_counter()
                try:
                    if role == "public_read":
                        hits = service.public.search(limit=5)
                        if not hits["items"] or PRIVATE_ACTION in json.dumps(
                            hits, ensure_ascii=False
                        ):
                            raise RuntimeError("Unexpected public result")
                    elif role == "public_write":
                        observed = (start + timedelta(seconds=len(samples))).isoformat()
                        service.public.apply(
                            [
                                Scan(
                                    publisher,
                                    Health.WORKING,
                                    observed,
                                    (item,),
                                    listing_parsed=True,
                                    mode="fixture",
                                )
                            ]
                        )
                    elif role == "private_read":
                        service.memory.read(user)
                        if service.memory.read(other)["experiences"]:
                            raise RuntimeError("A different synthetic account saw an experience")
                    else:
                        service.memory.put_experience(
                            user,
                            {
                                "title": f"합성 프로젝트 {len(samples) + 1}",
                                "action": PRIVATE_ACTION,
                                "status": "user_confirmed",
                            },
                            key=initial["id"],
                        )
                except Exception as error:
                    errors[type(error).__name__] += 1
                else:
                    samples.append(1000 * (time.perf_counter() - tick))
                wait = min(end - time.monotonic(), interval - (time.perf_counter() - tick))
                if wait > 0:
                    time.sleep(wait)
            return {**latency(samples), "errors_by_type": dict(errors)}

        with ThreadPoolExecutor(max_workers=len(ROLES)) as pool:
            tasks = {name: pool.submit(exercise, name) for name in ROLES}
            cpu = time.process_time()
            wall = time.monotonic()
            barrier.wait(timeout=10)
            results = {name: job.result(timeout=seconds + 20) for name, job in tasks.items()}
            elapsed = time.monotonic() - wall
            cpu_time = time.process_time() - cpu
        crash = recovery(directory)
        crash["ok"] = (
            crash["ok"]
            and crash["checks"]["committed_public_scans"] == results["public_write"]["n"]
            and crash["checks"]["private_experience_version"]
            == initial["version"] + results["private_write"]["n"]
        )
        versions = app.memory.read(user)["experiences"]
        persisted = bool(
            versions
            and versions[0]["version"] == initial["version"] + results["private_write"]["n"]
        )
        return {
            "fixture": "temporary_synthetic_only",
            "recorded_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "platform": sys.platform,
            "os_version": platform.mac_ver()[0] if sys.platform == "darwin" else platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "duration_requested_seconds": seconds,
            "workload_elapsed_seconds": round(elapsed, 4),
            "completed_24h": elapsed >= 86400 and seconds >= 86400,
            "effective_interval_seconds": interval,
            "threads": len(ROLES),
            "operations": results,
            "process_cpu_seconds": round(cpu_time, 5),
            "mean_cpu_percent_of_one_core": round(100 * cpu_time / elapsed, 3),
            "runner_peak_rss_start_bytes": start_rss,
            "runner_peak_rss_end_bytes": peak_rss(),
            "database_growth_bytes": {
                k: (directory / f"{k}.sqlite3").stat().st_size - v for k, v in before_bytes.items()
            },
            "crash_recovery": crash,
            "private_versions_persisted": persisted,
            "ok": all(x["n"] > 0 and not x["errors_by_type"] for x in results.values())
            and crash["ok"]
            and persisted,
            "external_api_calls": 0,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument("--seconds", type=float, default=30)
    duration.add_argument("--hours", type=float)
    parser.add_argument("--interval", type=float, default=0.25)
    args = parser.parse_args()
    report = run(args.seconds if args.hours is None else args.hours * 3600, args.interval)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
