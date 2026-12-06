# PROJECT CHIRON Public Alpha installation

[v0.4.2.dev0 개발판](../RELEASE-0.4.2.dev0.md)은 자격 기록의 판정 시각과 공고 본문 검토 경로를 시험하는 버전입니다. 기본 설치 대상은 공개판 v0.4.0입니다.

[v0.4.1rc2 검증용 후보와 설치 조건](../RELEASE-0.4.1rc2.md)

The v0.4.0 Public Alpha prepares four application documents as PDF and DOCX for local review. Install the optional document dependencies in a dedicated environment and connect a local AI client with the owner’s approval. Live recruitment-site form filling, applicant time savings and independent eligible-case recall remain unverified. [Installation and supported scope](../RELEASE-0.4.0.md), [local portfolio walkthrough (Korean)](../OWNER-APPLICATION-PILOT.md)

Use the v0.4.0 Public Alpha installation ZIP for a new installation or an update. GitHub lists the alpha as a pre-release. [Changes and verification limits](../RELEASE-0.4.0.md)

For an ordinary install or update, use the published release and its verified archive. Keep an existing newer candidate in place unless the owner requests a version change. For a frozen device test, start with the [device instructions](../DEVICE-VERIFICATION.md). [Update and data preservation](../UPDATE-AND-UNINSTALL.md)

## Install or update through your AI client

For a v0.4.0 install, check that its GitHub release is published and contains `project-chiron-v0.4.0.zip`. Use the tagged verifier to compare the archive digest and source commit. If the release is unavailable, keep the existing installation or explicitly choose the previous v0.3.3 Public Alpha. The public ZIP starts with one synthetic scholarship. The similarly named internal QA ZIP contains the historical validation cohort.

Send this to the AI agent you already use on your computer:

```text
https://github.com/jhchoi0309/Project-CHIRON
Install the CHIRON skill and MCP from this repository. Configure it for my current AI client and verify that it works.
```

For an update, send the same repository URL and this request.

```text
Update CHIRON to v0.4.0 Public Alpha. Preserve my personal data and existing client settings, then verify my installed connection.
```

The agent needs permission to read files and run local commands. It checks the release, picks the current client and previews the change. The current main branch selects v0.4.0 with `python scripts/fetch_release.py --output-dir ./chiron-download`. From a checkout of the release tag, run `python scripts/fetch_release.py --tag v0.4.0 --output-dir ./chiron-download` to verify the public installation ZIP. Pass the downloaded ZIP as `--source` and its verified digest as `--sha256` to `scripts/install.py update`, using your existing prefix, data directory and client scope. For offline use, verify the supplied ZIP against a separately trusted SHA-256 and extract it. The full QA kit retains the historical benchmark data. Use existing Git or GitHub CLI credentials for private mirrors. [Agent procedure](../AGENT-INSTALL.md), [published files and release notes](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.4.0)

## Local installation

Use [CPython 3.12 or later](https://www.python.org/downloads/) and a user-writable local disk. In the verified ZIP’s extracted directory containing `scripts/install.py`, preview the change, then install for one confirmed client and scope. The examples use the user scope for use across projects. For a single project choose `--scope project --project-dir "path to your project"`.

| Platform | Preview | Install the MCP |
| --- | --- | --- |
| macOS or Linux | `sh install.sh install --client auto --scope user --dry-run` | `sh install.sh install --client auto --scope user --yes` |
| Windows | `py -3 scripts/install.py install --client auto --scope user --dry-run` | `py -3 scripts/install.py install --client auto --scope user --yes` |

If the active session is ambiguous, use its confirmed client name: `codex`, `claude`, `gemini`, or `antigravity`. With the same client and scope, register both the setup skill (`chiron-install`) and the opportunity skill (`chiron-opportunities`) with a single command. For Codex use `python scripts/install_skill.py install --client codex --scope user --yes`, then `python scripts/install_skill.py status --client codex --scope user`. On Windows use `py -3` in place of `python`. Read your host's first-use consent before enabling it.

Alternatively, install the managed runtime and select your native plugin under `dist/plugins/`. Use one MCP registration method per client. Claude Desktop uses the MCPB and asks for confirmation inside the app. The MCPB delivers an MCP launcher. Check support for standalone skills separately. If the plugin needs a Node launcher, check the host's own runtime or the [official Node.js distribution](https://nodejs.org/en/download). Browser or mobile chat without a local shell requires a supported desktop host or a separately approved remote connection. [Client packages](../PLUGIN-DEVELOPMENT.md), [account and app limits](../NATIVE-AI-CONNECTION.md)

On **Apple Silicon macOS with CPython 3.14**, the release ZIP has a matching wheelhouse. From the extracted directory run `python3.14 scripts/install.py install --offline --client auto --scope user --yes` (use the known client name when needed). Other offline targets need wheels for the matching OS, CPU and Python ABI. Use the separately supplied lock hash and `--offline --wheelhouse "path to wheelhouse" --lock-sha256 HASH`. Use `--profile core` only for the standalone core. The MCP profile installs the server and SDK. [Device verification](../DEVICE-VERIFICATION.md)

## Fetch a first official notice

From the installed kit, run `sh install.sh refresh-public` on macOS or Linux, or `py -3 scripts/install.py refresh-public` on Windows. The operation records its source and first failed stage. A fresh public install starts with one fictional notice. [Source and limits](../LIVE-COLLECTION.md)

## Verify the installation and keep your data

Run `python scripts/install.py doctor`. Restart the actual client in the registered scope. Ask it to search for `장학`, open a result and compare its ID, URL, evidence and observation time. The public kit includes exactly one synthetic scholarship (detail contains `fixture:install` in `source_ids` and `official_url=null`). The initializer reports `sample_mode=fixture`. Its example.org URL is reserved for testing. An official publisher URL applies to an actual notice. Record actual calls and any missing data. Distinguish the SDK handshake (L2), a call made by the application (L3) and tool selection by the model (L4). An empty existing database can have no sample match.

New installations of the public kit start with a synthetic scholarship for testing. The full internal QA kit retains 218 historical public records. A matching result in either kit does not establish that a scholarship is accepting applications today. Older personal databases require an explicit backed-up migration. Approved local clients share an OS user's data directory. The public and personal databases are separate. The defaults are `%LOCALAPPDATA%\CHIRON` on Windows, `~/Library/Application Support/CHIRON` on macOS and `$XDG_DATA_HOME/chiron` on Linux (or `~/.local/share/chiron`). Set an absolute `CHIRON_DATA_DIR` to use another location on a new installation. [Personal memory and permissions](../LOCAL-MEMORY.md)

View `python scripts/install.py status` and reuse the same prefix for `repair`, `update --source PATH` and `uninstall --yes`. Removing the managed runtime preserves personal data. Remove a separately installed skill using `python scripts/install_skill.py uninstall --client codex --scope user --yes` with the same client and scope, or remove a native package in the host app. [Lifecycle](../UPDATE-AND-UNINSTALL.md), [verified platforms](../TESTING-MATRIX.md), [한국어 설치 안내](../INSTALLATION.md)

During the earlier v0.3.1 unauthenticated Mac installation, Python could not verify the GitHub TLS certificate. The agent downloaded the official ZIP using curl with TLS verification, checked the published SHA-256 and all 152 members with the tagged verifier, and chose CPython 3.14 for the bundled wheels. The full setup and restarted Codex check took 4 minutes 32 seconds in that trial. [Verified commands](../TROUBLESHOOTING.md), [independent install record](../../verification/v031/blind-install.json)
