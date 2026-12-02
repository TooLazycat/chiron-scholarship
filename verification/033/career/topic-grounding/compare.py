"""Compare named-topic abstentions through the existing per-question service evaluator."""

import hashlib
import json
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(source, panel_file):
    root = HERE.parents[3]
    sys.path[:0] = [str(source), str(root)]
    scorer = HERE.parent / "compare.py"
    measure = runpy.run_path(str(scorer))["measure"]
    panel = panel_file.read_bytes()
    return {
        "panel_sha256": hashlib.sha256(panel).hexdigest(),
        "service_evaluator_sha256": hashlib.sha256(scorer.read_bytes()).hexdigest(),
        "applications_sha256": hashlib.sha256(
            (source / "chiron/applications.py").read_bytes()
        ).hexdigest(),
        "panels": {name: measure(data) for name, data in json.loads(panel).items()},
    }


if __name__ == "__main__":
    panel_file = Path(sys.argv[2]) if len(sys.argv) == 3 else HERE / "panel.json"
    print(json.dumps(main(Path(sys.argv[1]).resolve(), panel_file), ensure_ascii=False, indent=2))
