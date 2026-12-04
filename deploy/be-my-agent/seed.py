"""Build the synthetic public demo snapshot."""

from pathlib import Path

from chiron.scholarship_demo import seed_scholarship_demo
from chiron.service import Chiron


def seed(data: Path):
    data.mkdir()
    records = seed_scholarship_demo(Chiron(data))
    if len(records) != 5 or {path.name for path in data.iterdir()} != {"public.sqlite3"}:
        raise RuntimeError("The contest snapshot must contain one public database and five fixtures")


if __name__ == "__main__":
    seed(Path("/opt/chiron/public-data"))
