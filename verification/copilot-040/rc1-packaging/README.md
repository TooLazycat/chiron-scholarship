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
