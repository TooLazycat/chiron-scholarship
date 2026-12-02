# M01–M03 collection and parser comparison

Date of review and measurement: 2026-12-02. The product retains its current HTML reader and source, robots, identity and rule-validation boundaries. Three named external packages and the smaller lxml backend were exercised on an Apple M1 MacBook Air with 8 GB RAM, using CPython 3.12 and isolated temporary homes. Playwright's package was inspected separately.

## Collection through the normal CLI

A fresh temporary public store imported the SNU department, discovered two official links, rejected the static scholarship page with `HOLDOUT_REQUIRED`, and validated the notice board against two novel rows on page two. Two repeated scans each returned four unique public records and matched two detailed notices within the four-read budget. The existing CLI's direct HTTPS attempt stopped while resolving the robots endpoint. The successful collection above is a replay of an abbreviated public capture. [CLI inputs and verifier](../../collection-032/verify_collection.py) · [CLI receipt](onboarding.json)

## Matched parsing and recovery

Each arm used the same two-page reconstruction, 25 independently labelled rows from the existing SNU fieldwork, two body substitutions and a synthetic permalink change. On this existing development panel, every arm found the target board, returned 25/25 correct title/permalink pairs and the next listing, accepted 2/2 matching details and refused both mismatched bodies. On drift all five initially failed, then the common CHIRON rule factory recovered 1/1 change, validated on 2 fresh fixtures and recollected 4 records including 3 details. The failed and repaired scans took one and five logical fetches respectively. No arm made HTTP requests. On the simpler SNU replay each took four logical reads. [All arm receipts, input hashes and p95](comparison.json)

| Matched HTML reader | Median for 25 rows (30 warm trials) | Peak process RSS | macOS CP312 compressed dependency closure |
| --- | ---: | ---: | ---: |
| v0.3.1 CHIRON | 1.123 ms | 42.66 MiB | Existing product |
| Development CHIRON | 1.114 ms | 42.81 MiB | Existing product |
| lxml 6.2.1 | 0.898 ms | 46.16 MiB | 1 wheel, 8,806,413 bytes |
| Scrapy 2.20.0 | 0.914 ms | 66.78 MiB | 49 wheels, 21,946,056 bytes |
| Scrapling 0.5.2 | 0.954 ms | 48.28 MiB | 8 wheels, 10,358,476 bytes |

The benchmark feeds DOM events from each reviewed backend into CHIRON’s existing link reader. Scrapy uses HtmlResponse and Parsel's lxml tree. Scrapling uses its pinned parser's internal tree; updating this benchmark requires rechecking that private interface. This compares the parsing component. Scheduling, throttling, routing, trust and identity all stay under the same CHIRON implementation. The RSS includes interpreter, module imports, integrity validation and fixtures. Timings exclude integrity validation. A single-board sample and single machine support no broad throughput claim. The faster component did not reduce reads or improve coverage.

A separate synthetic experiment exercised Scrapling's own SQLite-backed adaptive selector with an isolated store and the upstream default threshold. After a CSS class changed it recovered the correct notice from two candidates. After that notice disappeared, it returned the other notice. Both fixed CSS selectors returned no matches for both cases. A suggested replacement needs independent verification. [Two-case selector receipt](selector-drift.json) · [Runnable probe](compare_selectors.py)

## Two additional official notices

The full rendered SNU listing on page 4 and two previously unseen detail captures were fetched via the public web connector. The IDs were absent from the prior release’s fieldwork, recruitment and v031 verification directories. These are historical notices from the same department and part of this development experiment. The team's independent 20 are untouched. Raw pages contain public contact details and are not redistributed. The receipt records the capture hashes, article IDs/URLs, method, benchmark hash and results. Byte-identical replay requires those captures; later live HTML can change. [Full-page results](official-pages.json) · [Source listing](https://sees.snu.ac.kr/community/notice?page=4) · [Research internship](https://sees.snu.ac.kr/community/notice?bbsidx=18568&md=v&page=4) · [Contest](https://sees.snu.ac.kr/community/notice?bbsidx=19069&md=v&page=4)

All four listing readers returned 25 records, the two labelled titles and page 5. The matched detail comparison below uses the baseline CHIRON reader or Trafilatura's default extracted text, passed unchanged to the same CHIRON source/identity checker. Four short labelled facts cover one application date and one body condition/topic in each notice. A candidate can retain the literal fact while failing to produce a verifiable structured field.

| Detail input | Labelled body spans (4) | Matching identities (2) | Swapped bodies accepted (2) | Correct structured deadlines (2) | Two-body median / peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original HTML, release | 4 | 2 | 0 | 1 | 13.93 ms / 39.00 MiB |
| Original HTML, development | 4 | 2 | 0 | 1 | 14.22 ms / 38.92 MiB |
| Trafilatura 2.4.0 plaintext, development | 4 | 0 | 0 | 0 | 16.09 ms / 53.70 MiB |

The CHIRON HTML path recovered the contest deadline of 2026-09-28 18:00 KST. The internship text includes September 4 but its deadline remained unresolved. Trafilatura preserved all four strings while its output failed the current first-line title gate for both notices and lacked the original HTML content hash. It did not improve this integration path. Scrapy, lxml and Scrapling list-only arms used the same CHIRON detail parser and are not separate detail extraction algorithms.

## Upstream review and replacement costs

| Release and source revision | Method and package boundary | Compatibility and maintenance | Selection |
| --- | --- | --- | --- |
| [Scrapling 0.5.2](https://pypi.org/project/scrapling/0.5.2/) · [source](https://github.com/D4Vinci/Scrapling/commit/e00416f065f4793e2f2f01a48b2c8787560fbdda) · [docs](https://scrapling.readthedocs.io/) | CSS/XPath parsing and optional adaptive structural similarity, BSD-3-Clause. The main wheel is 190,093 bytes. The parser uses compiled dependencies. | Released Nov 29, Python >=3.10, declared 3.12–3.13, 3.14 unconfirmed. Upstream declares OS independent. | Benchmark adapter only. Adaptive persistence and replacement identity would add maintenance. |
| [Scrapy 2.20.0](https://pypi.org/project/Scrapy/2.20.0/) · [source](https://github.com/scrapy/scrapy/commit/4a421e451845ac0b3047402e43dc285a37ca7664) · [docs](https://docs.scrapy.org/en/latest/) | Event-driven crawler, scheduler, pipelines, selectors using Parsel/lxml. BSD-3-Clause. Main wheel 451,845 bytes. | Released Nov 6, Python >=3.11, declares 3.12–3.14. Upstream declares OS independent. | Benchmarked HtmlResponse and selectors. Default CHIRON fetcher owns permitted hosts, robots, budgets and failures. A scheduler migration would require separate testing. |
| [Trafilatura 2.4.0](https://pypi.org/project/trafilatura/2.4.0/) · [source](https://github.com/adbar/trafilatura/commit/195a969613c8f262128b7238b534d372a56db2f5) · [docs](https://trafilatura.readthedocs.io/) | Heuristic main text and boilerplate extraction, metadata and fallbacks. Apache-2.0. Main wheel 183,984 bytes, 13 transitive-inclusive wheels totaling 11,381,098 bytes. | Released Nov 23, Python >=3.10, declares 3.12–3.14, macOS/Microsoft/POSIX. | An alternate reader would need original-title and source-span mapping. The unchanged text failed the gate. |
| [Playwright 1.65.3](https://pypi.org/project/playwright/1.65.3/) · [source](https://github.com/microsoft/playwright-python/commit/ac446742fb7703105365fa01ace4e9a8023175f2) · [docs](https://playwright.dev/python/docs/intro) | Browser automation, Apache-2.0. The inspected macOS arm64 wheel is 48,759,625 bytes, SHA-256 `eace3b4f17ff65d44c2460b1abdbc01e8722b0680527ef6c0055ef2175b8947e`. Browser binaries are additional downloads. | Released Dec 1, Python >=3.10, declares 3.12–3.14. Driver and browser builds differ by OS. | Package inspected, browser execution, RSS and render speed unmeasured. The static source and its DNS failure supplied no evidence of a JS gap. |
| [lxml 6.2.1](https://pypi.org/project/lxml/6.2.1/) · [source](https://github.com/lxml/lxml/commit/a5004e9b37769ef8d57671de3743f87ef8a5d59c) · [docs](https://lxml.de/) | libxml2-backed DOM and XPath, BSD-3-Clause with bundled components and license notices. CP312 universal2 binary 8,806,413 bytes. | Released Nov 29, Python >=3.8, declares 3.12–3.14. | Fastest measured listing reader. Same validated output and read budget as the existing backend. |

All versions are pinned to the review date. Only macOS arm64 CPython 3.12 ran here. Runtime on Windows, Linux or other Python versions remains unverified. No trained weights or external training corpora were used. PyPI’s version-specific vulnerability feed listed no advisories for the 61 pinned default wheels in this environment. The inventory records the resolved conditional dependencies, exact file sizes, licenses, source URLs and matching SHA-256. Feed silence does not establish native code security or replace future advisory review. [Benchmark-only wheel inventory](wheels.json)

## Replay

From the repository root, prepare a clean CPython 3.12 virtual environment and an offline wheelhouse of **the verified macOS files** in the inventory. Install from wheels only and use `pip check`. The product's runtime dependency list and installers have no dependency on this benchmark. Use a temporary home with no credentials, a separate current directory and no production data. The sample runner creates a fresh public DB and never supplies a private database.

```sh
python3 -m venv /tmp/chiron-collection-eval
/tmp/chiron-collection-eval/bin/python -m pip install --no-index --only-binary=:all: --find-links="$WHEELHOUSE" 'scrapling==0.5.2' 'scrapy==2.20.0' 'trafilatura==2.4.0'
/tmp/chiron-collection-eval/bin/python -m pip check
/tmp/chiron-collection-eval/bin/python -I verification/prebuilder-oss/collection/compare.py --source-root "$CHECKOUT" --backend CHIRON
/tmp/chiron-collection-eval/bin/python -I verification/prebuilder-oss/collection/compare.py --source-root "$CHECKOUT" --backend Scrapy
/tmp/chiron-collection-eval/bin/python -I verification/prebuilder-oss/collection/compare.py --source-root "$CHECKOUT" --backend scrapling
/tmp/chiron-collection-eval/bin/python -I verification/prebuilder-oss/collection/compare.py --source-root "$CHECKOUT" --backend lxml
/tmp/chiron-collection-eval/bin/python -I verification/prebuilder-oss/collection/compare_selectors.py
/tmp/chiron-collection-eval/bin/python -I verification/prebuilder-oss/collection/compare_pages.py --source-root "$CHECKOUT" --captures "$CAPTURES" --backend trafilatura
```

Use an export of the v0.3.1 tag for the baseline and the development checkout for the other arms. The script reads the same committed benchmark fixtures for both. For the full-page run, `official-0.html` is the listing, followed by the internship and contest as `official-1.html` and `official-2.html`. Repeat the command with `CHIRON` for the baseline and each list backend with the same three inputs. Replacement or rollback for every candidate consists of removing the benchmark-only adapter and its temporary environment.
