# Contest release and verification record

## Release boundaries

| Layer | State |
| --- | --- |
| Product | Published CHIRON v0.3.3 wheel at tag commit `e215066`. |
| build.5 | Be My Agent review passed for commit `0b8b5e7`. Seven public read-only lookup tools. |
| build.6 | Code commit `ddf76e2`. Linux container and MCP checks passed. Submitted to the Builder as `0.3.3-build.6` on a separate MCP resource. |
| Operating endpoint | Pending account-level confirmation of compute rate and post-credit behavior. |
| Final competition submission | Pending owner instruction. |

The contest says development-environment and model-token support is free within
the assigned limits. Team onboarding describes the allowance as a model-token
limit. The MCP release confirmation shows a running compute charge and supplies
no unit price. The public notices and the workbench do not establish the
compute price or whether the account stops at zero credit. Operating deployment
therefore remains paused. [Contest rules](https://arena.aifactory.space/bemyagent)

## Completed verification

The local receipt in [build6-local.json](build6-local.json) is measured with
the official wheel under Streamable HTTP over in-process ASGI on Apple Silicon.
It covers all 11 advertised tools, four unchanged ranking replays, known and
invented notice queries, the two dated official notices, rejection of invalid
profile and restricted evidence requests, and database integrity. Its millisecond
values measure only gateway and engine work. The Linux workflow exercises the
container's localhost endpoint. [Linux container and MCP verification](https://github.com/jhchoi0309/Project-CHIRON/actions/runs/47333104762)

Builder natural-language latency, usage, and an operating endpoint require
vendor deployment and a separate measurement.

## Builder acceptance cases after activation

| Request | Required evidence |
| --- | --- |
| Find the official first-round national scholarship and work-study notices and give their deadlines and links. | Search both records, use the same IDs for detail and evidence, and distinguish the student and document deadlines. |
| Show the observed versions of the national scholarship and identify the source and its latest observation. | Call history, sources, and source status. Carry the dated snapshot label. |
| Which sources and notices does CHIRON cover, and is an invented program present? | Call coverage and search. Return a bounded empty result with no fabricated title or link. |
| Compare the first-year and third-year synthetic results for the year-restricted scholarship. | Show compatible eligibility and ranking changes with an explicit synthetic label. |
| Compare synthetic one-off aid and campus work, then prepare the synthetic application's schedule. | Preserve one-off versus weekly estimates, test missing preparation hours, and show evidence verification without draft prose. |

Once activated within verified credit-only terms, record the deployed revision,
operating endpoint without credentials, test timestamps and per-request elapsed
time, repeat outcomes, failure responses, and before/after credit totals with
their report timestamps. Keep checkout, publisher permissions and contest
submission outside the verification run.
