"""Read two pinned, public HWP5 fixtures with independently staged parser sources.

Use an isolated interpreter with six available, an empty temporary HOME and no user DB.
Only imports the parser after checking the exact fixture and dependency bytes.
"""

import argparse
import hashlib
import json
import resource
import sys
import tarfile
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

ARCHIVE_SHA = "85146a1d0ef2a4bd356b2f15f78d172fbe85f9f1fc8c2d8d2a9f65ed23113328"
OLE = {
    "__init__.py": "719e959251c94a8332354270e733ff8638781bf1ec6a9f921902a0b055692456",
    "olefile.py": "17256b61ff3108dcc2ac3e6c6af8b61d359fa1c3ed647424be556331b892e93d",
    "LICENSE.txt": "cf1498d5b834b3758a89d06d224a1502c54a28b3a852f46130b761deaa4890d1",
}
SAMPLES = {
    "sample-5017.hwp": "ff3faae938610fcfbedc21c27c507ca0cc038b44872b65d10fcad0b55af67ba2",
    "footnote-endnote.hwp": "4f580388ac5d320a4abe141d0886b7aff296a14a573c2ceac6dcc5fbda05b820",
}


def verify(path, expected):
    if path.stat().st_size > 1_000_000 or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Input differs from the reviewed file: {path.name}")


def probe(args):
    verify(args.archive, ARCHIVE_SHA)
    for name, digest in SAMPLES.items():
        verify(args.samples / name, digest)
    for name, digest in OLE.items():
        verify(args.olefile / name, digest)
    with TemporaryDirectory(prefix="chiron-hwp-reviewed-") as folder:
        stage = Path(folder).resolve()
        (stage / "olefile").mkdir()
        for name in OLE:
            (stage / "olefile" / name).write_bytes((args.olefile / name).read_bytes())
        prefix = "pyhwp-0.1b15/src/"
        with tarfile.open(args.archive) as source:
            for entry in source.getmembers():
                if not (
                    entry.isfile()
                    and entry.name.startswith(prefix + "hwp5/")
                    and entry.name.endswith(".py")
                ):
                    continue
                path = stage / entry.name.removeprefix(prefix)
                if not path.resolve().is_relative_to(stage):
                    raise ValueError("Unexpected parser source path")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(source.extractfile(entry).read())
        sys.path.insert(0, str(stage))
        import olefile
        import six
        from hwp5.binmodel import Hwp5File

        observations = {}
        for name in SAMPLES:
            start = perf_counter()
            doc = Hwp5File(str(args.samples / name))
            sections = doc.bodytext.section_indexes()
            models = list(doc.bodytext.section(0).models())
            types = Counter(m["type"].__name__ for m in models)
            # The upstream test_binmodel.py gives explicit record offsets and field values.
            if name == "sample-5017.hwp":
                record = models[32]
                wanted = {
                    "col": 0,
                    "row": 0,
                    "rowspan": 1,
                    "colspan": 1,
                    "width": 20227,
                    "height": 282,
                }
                index, kind = 32, "TableCell"
            else:
                record = models[6]
                wanted = {"splitter_margin_top": 850, "splitter_margin_bottom": 567}
                index, kind = 6, "FootnoteShape"
            observed = {k: record["content"].get(k) for k in wanted}
            observations[name] = {
                "version": list(doc.header.version),
                "sections": sections,
                "section0_records": len(models),
                "model_counts": {
                    k: types[k] for k in ("TableBody", "TableCell", "FootNote", "EndNote")
                },
                "upstream_check": {
                    "section": 0,
                    "record": index,
                    "type": record["type"].__name__,
                    "fields": observed,
                    "matches": observed == wanted and record["type"].__name__ == kind,
                },
                "wall_ms": round((perf_counter() - start) * 1000, 2),
            }
        return {
            "pyhwp_source_sha256": ARCHIVE_SHA,
            "pyhwp_commit": "1b9f3eb82c1e488e0c5259f16dfc679840596898",
            "olefile_commit": "ae8e110e90965f2648052b29f1b3da2c39465001",
            "olefile_version": olefile.__version__,
            "olefile_sha256": OLE,
            "six_version": six.__version__,
            "six_sha256": hashlib.sha256(Path(six.__file__).read_bytes()).hexdigest(),
            "fixture_sha256": SAMPLES,
            "observed": observations,
        }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--archive", type=Path, required=True)
    cli.add_argument("--olefile", type=Path, required=True)
    cli.add_argument("--samples", type=Path, required=True)
    args = cli.parse_args()
    resource.setrlimit(resource.RLIMIT_CPU, (6, 6))
    resource.setrlimit(resource.RLIMIT_FSIZE, (2_000_000, 2_000_000))
    result = probe(args)
    result.update(
        python=sys.version.split()[0],
        process_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        * (1 if sys.platform == "darwin" else 1024),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
