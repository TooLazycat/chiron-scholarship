# CHIRON v0.3.3 on Be My Agent

The contest image installs the published v0.3.3 wheel after checking its
SHA-256. Be My Agent uses the repository-root Dockerfile, container port
8000, Streamable HTTP at `/mcp`, and readiness at `/readyz`.

The approved build.5, commit `0b8b5e7`, remains the baseline with seven
public lookup tools. This build.6 candidate adds four read-only tools backed
by the same installed wheel. The frozen store has five synthetic examples and
two dated official notices from the Korean Scholarship Foundation.

| Tool | Existing v0.3.3 engine | Contest scope |
| --- | --- | --- |
| `evaluate_eligibility` | Rule and evidence checks | Fixed synthetic profiles. Official notices return an evidence summary and `NEEDS_VERIFICATION`. |
| `recommend_opportunities` | Matching and ranking | Fixed synthetic profiles and known synthetic notices. Confirmed eligibility and missing evidence appear separately. |
| `compare_funding` | Financial support comparison | Synthetic awards, work estimates and conditional combinability. Unknown totals remain empty. |
| `prepare_application` | Writing context, draft fact checks, and preparation scheduling | Synthetic experience evidence and two test availability windows. It returns verification metadata and proposed slots. |

Only the fixed case IDs, curated notice IDs and bounded structured options are
accepted for the new tools. The public gateway loads no private store or
personal records. Model-supplied extraction proposals and raw document excerpts
remain outside the contest tool contract.

## Verification

Run `python deploy/be-my-agent/verify_build6.py` in a v0.3.3 MCP environment
with the contest adapter modules available. The workflow also builds the
image and calls the running container over TCP. See
[`build6-operations.md`](build6-operations.md) for the verification and
release status.

## Official snapshot

- [2027 spring student aid, first application round](https://www.kosaf.go.kr/ko/notice.do?mode=view&seqNo=21508)
- [2027 spring campus work-study, first application round](https://www.kosaf.go.kr/ko/notice.do?mode=view&seqNo=21507)

Both notices list a student application deadline of 2027-01-07 18:00 KST and a
separate deadline for documents and household consent of 2027-01-14 18:00 KST.
These are dated stored observations. The source notices govern current status.

[Builder MCP documentation](https://docs.be-myagent.ai/provider-guide/flow/editor/mcp)
