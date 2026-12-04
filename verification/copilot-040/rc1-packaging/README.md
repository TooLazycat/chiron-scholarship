# v0.4.0rc1 package verification

Run the recipe on macOS arm64 with CPython 3.14, the exact build backend in `pyproject.toml`, and nine optional wheels matching [the hash lock](../dependencies/macos-arm64-cp314.lock). Use a fresh output directory. The recipe reads one Git commit, the v0.3.3 public installation ZIP, and the `7fe10d7` development installation ZIP. It does not configure the current user's AI client.

```sh
python verification/copilot-040/rc1-packaging/build_candidate.py \
  --commit "$CANDIDATE_COMMIT" --baseline "$V033_ZIP" --dev-zip "$DEV040_ZIP" \
  --extra-wheels "$OPTIONAL_WHEELHOUSE" --release-root "$CANDIDATE_DIRECTORY"
```

The builder checks out the requested commit in a temporary directory and builds the public installer and Python wheel twice. It compares the standalone wheel and seven client packages to their embedded copies. The Core SBOM lists three macOS Python ABI targets. A separate SBOM records the wheels supplied for offline installation on macOS arm64 CPython 3.14. The application extras SBOM uses the hashes and advisory responses captured in [the previous dependency evaluation](../dependencies/README.md). Optional wheels and browser binaries are supplied separately.

Each upgrade uses a disposable home directory and the actual installation command. The v0.3.3 run includes a clean RC install. The development upgrade creates and verifies one synthetic application before updating, compares every preexisting table and row with the migrated DB, checks the backup, and rereads the eight document files and credential files. An existing writer, reader, and revoked client each attempt to access the application after migration. The owner never enables the new scopes in this exercise.

After validation the destination contains the source archive, installer, wheel, client packages, SBOMs, digests and both upgrade results. The builder rereads the saved files under the full commit ID. No release or tag is published.

## Results for the frozen candidate

The installer for `94a33c3` has SHA-256 `922ed9cba600329840df42189d77b74ad4cc2eea5bc88b5d78d267197a0b69df`. Both builds produced the same installer and wheel. All 13 saved artifacts were read back. The v0.3.3 store migrated from schema 3 to 7. The v0.4.0.dev0 store migrated from 6 to 7, preserving 27 rows across 16 existing tables and eight generated documents. [Artifact manifest](identity.json), [v0.3.3 upgrade](upgrade-from-v033.json), [development upgrade](upgrade-from-dev.json), [local quality gate](local-gate-94a33c3.json)

The OSV batch query on 2026-12-04 covered 37 distinct PyPI name and version pairs from the Core and optional wheel sets. It returned no advisory IDs for those versions. Embedded browser and native binaries were outside the query. [Package list, query and response digests](advisories-94a33c3.json)

All three native runners first completed the data migration, permission and Chromium checks, then failed the final document-content check. The old evaluation reader skipped text inside Word tables in four of the 16 outputs. The original result includes per-file checks and the digest of the downloaded Actions log. [Original run on the product commit](native-94a33c3.json)

With the corrected independent reader, the same two employers' files passed all evidence checks (16/16). Four copies with the action removed from the résumé and experience tables and the file hash recomputed failed exactly the evidence check. [Originals and altered copies](table-readback.json)

The corrected evaluator ran both synthetic applications on macOS 15, Windows 2025 and Ubuntu 22.04. Each host verified 16 output files, stopped before submission and preserved the preexisting account permissions. Linux verified the existing configuration's extended attributes and Windows verified its access control list. [Three-runner readback and checkout identity](native-b49cdf1.json), [Mac regression on the same verification commit](local-gate-b49cdf1.json)
