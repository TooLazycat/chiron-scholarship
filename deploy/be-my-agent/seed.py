"""Build the curated public contest snapshot."""

from pathlib import Path

from official_seed import seed_official

from chiron.scholarship_demo import seed_scholarship_demo
from chiron.service import Chiron


def seed(data: Path):
    data.mkdir()
    service = Chiron(data)
    synthetic = seed_scholarship_demo(service)
    official = seed_official(service)
    if (len(synthetic), len(official)) != (5, 2) or {path.name for path in data.iterdir()} != {
        "public.sqlite3"
    }:
        raise RuntimeError("Expected five fixtures and two official records in one public database")


if __name__ == "__main__":
    seed(Path("/opt/chiron/public-data"))
