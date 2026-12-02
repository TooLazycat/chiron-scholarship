# CHIRON verification records

The [v0.3.3 release verification](v033/README.md) records the published tag, source commit, local builds, GitHub digests for all ten assets, and installation from the downloaded release ZIP. The [Public Alpha release notes](../docs/RELEASE-0.3.3.md) cover installation and supported environments. The [v0.3.3 development results](033/README.md) and [v0.3.2 product verification](032-next/README.md) are on `main`. Use the [Git bundles and SHA-256 checksums](../checkpoints/v0.3.3/README.md) to restore the original commit history for per-commit comparisons.

The v0.3.1 Public Alpha records include the [frozen product and regression run](v031/product-suite.json), [native client matrix](v031/matrix.json), [public archive audit](v031/archive-audit.json), and [source observations](v031/source-observations.json). The [device instructions](../docs/DEVICE-VERIFICATION.md) identify which machines have results and how to run the remaining checks.

Earlier records include the [v0.2.2rc2 device and collection report](rc2/README.md) and the [v0.2.2rc1 private CI run](run-46162002022.md).

## Archived v0.2.2rc1 native verification

The original verification branch ran the release wheel from local commit `205b84e64686ad143557c576ce41c15b857a3474`. At that time, the default branch still carried an earlier release. The CI runner checked the wheel SHA-256 and the Git contents of each supporting script before creating a temporary test directory. The installed engine and fixtures came from the same audited wheel.

Three standard hosted runners run Python 3.14. They install the actual release, compare all 218 public ID/URL pairs, and exercise REST, stdio and Streamable HTTP on loopback. Windows Server 2025 evidence applies to that runner. Actual AI clients and natural-language routing have separate L3/L4 gates. The separate Ubuntu collection job measures the ten preregistered universities and their previously identified public boards. Static HTML is retrieved by CHIRON with normal DNS, TLS, robots and resource limits. Known board and article URLs are a separate, labelled experiment. An available article may have left the current first listing page.

Four published application cutoffs and four eligible-group values were fixed before CI using the original notices. The Sunchon cutoff is the latest time if capacity remains. Dongshin's event end is excluded from deadline scoring. Kookmin's compound qualifications are excluded from the simple eligibility comparison. The strict eligibility metric compares normalized full group wording and document evidence. Precision uses returned values on gold-labelled articles, provision uses all labelled articles including failed downloads. No returned values means undefined precision. See `field_panel.json` for the source URLs. Raw HTML, DB files and personal data stay outside repository and Actions output. Job summaries retain aggregate scores, source-specific error codes and ISO deadlines.

The workflow runs only on a push that changes its own definition on this verification branch, uses a read-only repository token, and has job timeouts of 15 minutes for the three native jobs and 14 minutes for the separate Ubuntu job. No deployment, artifact storage, caches or model accounts are used. An incomplete field or transport gate appears as a failing step and its report remains available in the original run.

