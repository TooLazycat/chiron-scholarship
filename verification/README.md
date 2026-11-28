# CHIRON verification records

The latest device and collection evidence is in the [v0.2.2rc2 report](rc2/README.md). This directory also preserves the inputs and results for the [previous private CI run](run-46162002022.md).

## Archived v0.2.2rc1 native verification

The original verification branch ran the release wheel from local commit `205b84e64686ad143557c576ce41c15b857a3474`. At that time, the default branch still carried an earlier release. The CI runner checked the wheel SHA-256 and the Git contents of each supporting script before creating a temporary test directory. The installed engine and fixtures came from the same audited wheel.

Three standard hosted runners run Python 3.14. They install the actual release, compare all 218 public ID/URL pairs, and exercise REST, stdio and Streamable HTTP on loopback. Windows Server 2025 evidence applies to that runner. Actual AI clients and natural-language routing have separate L3/L4 gates. The separate Ubuntu collection job measures the ten preregistered universities and their previously identified public boards. Static HTML is retrieved by CHIRON with normal DNS, TLS, robots and resource limits. Known board and article URLs are a separate, labelled experiment. An available article may have left the current first listing page.

Four published application cutoffs and four eligible-group values were fixed before CI using the original notices. The Sunchon cutoff is the latest time if capacity remains. Dongshin's event end is excluded from deadline scoring. Kookmin's compound qualifications are excluded from the simple eligibility comparison. The strict eligibility metric compares normalized full group wording and document evidence. Precision uses returned values on gold-labelled articles, provision uses all labelled articles including failed downloads. No returned values means undefined precision. See `field_panel.json` for the source URLs. Raw HTML, DB files and personal data stay outside repository and Actions output. Job summaries retain aggregate scores, source-specific error codes and ISO deadlines.

The workflow runs only on a push that changes its own definition on this verification branch, uses a read-only repository token, and has job timeouts of 15 minutes for the three native jobs and 14 minutes for the separate Ubuntu job. No deployment, artifact storage, caches or model accounts are used. An incomplete field or transport gate appears as a failing step and its report remains available in the original run.

