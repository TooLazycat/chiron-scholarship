# Installed wheel and public archive

The receipt covers product commit `4766e2651990b545e2f86dfc4ce0f5f84f72d6ec`, tree `fc72d0ce2390e5e8340b85a3028aef175e57942a`. The builder packaged that Git object as 0.3.2rc1. The archive and wheel were built for local verification.

The run used macOS arm64, CPython 3.14.7 and the pinned setuptools build environment. The public ZIP contained 161 verified files and embedded the same 311,150-byte wheel tested in a fresh virtual environment. The ZIP includes the macOS arm64 CPython 3.14 wheelhouse. The check installed dependencies from its hash lock, ran `pip check`, and called the installed console script from outside the source directory with an empty home.

| Installed path exercised | Result |
| --- | --- |
| Upgrade from the authenticated v0.3.1 wheel | Schema 7 → 8. The comparison column was present, and the complete public search item matched its pre-upgrade value. |
| Fresh public database | One authored fixture using zero direct HTTPS requests. The builder manifest created no database. |
| Builder public contract | Search, detail, evidence, history, sources, source status and coverage returned results from the installed application. |
| M16 discovery and evaluation | The installed registry matched the Git blob, and the two bundled PDFs matched their recorded digests. pypdf 7.2.0 passed 2/2 and the native baseline passed 1/2. |
| Archive contents | All file digests matched the release manifest. The public archive omitted the verification and benchmark directories. |

The run created only synthetic public databases. The receipt records artifact digests in [receipt.json](receipt.json). Windows, Linux, and other Python versions require separate installed-package runs.

## Reproduce on macOS arm64

Use a pinned build environment matching `pyproject.toml`, a CPython 3.14 interpreter, the reviewed macOS arm64 CPython 3.14 wheelhouse, and the official v0.3.1 baseline wheel. Supply a local Git revision and a receipt destination outside the checkout. The builder and the installer both use offline package inputs.

```sh
python3 -I verification/prebuilder-oss/package/verify.py \
  --revision "$REVISION" \
  --build-python "$BUILD_PYTHON" --runtime-python "$PYTHON314" \
  --wheelhouse "$MACOS_ARM64_CP314_WHEELHOUSE" \
  --baseline-wheel "$PUBLIC_V031_WHEEL" \
  --output "$RECEIPT_PATH"
```

The verifier compares the supplied baseline wheel with its published SHA-256 in `verification/v031/published-downloads.json`. Local build products, virtual environments and databases are removed when verification ends.
