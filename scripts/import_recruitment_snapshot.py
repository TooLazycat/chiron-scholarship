"""Read the dated public recruitment snapshot from a source checkout."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from chiron.recruitment_snapshot import main  # noqa: E402

if __name__ == "__main__":
    main()
