"""Local owner controls for portfolio review and resumable application preparation."""

import json
from pathlib import Path

from .application_copilot import ApplicationCopilot
from .core import ChironError
from .master_portfolio import KINDS


def register(commands):
    root = commands.add_parser(
        "copilot", help="Prepare job-specific documents in private local storage"
    )
    actions = root.add_subparsers(dest="action", required=True)
    p = actions.add_parser(
        "polish-handoff", help="Write selected source-grounded prose for a local editor"
    )
    p.add_argument("key")
    p.add_argument("output", type=Path)
    p.add_argument(
        "--kind", action="append", choices=["resume", "cover_letter", "experience", "portfolio"]
    )
    p.add_argument(
        "--question", action="append", help="Limit cover-letter editing to this question ID"
    )
    p = actions.add_parser(
        "writing-request", help="Prepare a scoped writing request for a local client"
    )
    p.add_argument("key")
    p.add_argument("output", type=Path)
    p.add_argument(
        "--kind",
        choices=["resume", "cover_letter", "experience", "portfolio"],
        action="append",
        required=True,
    )
    p.add_argument("--question", action="append")
    p.add_argument(
        "--skill", choices=["im-poet", "k-humanizer", "humanize-korean"], action="append"
    )
    p.add_argument("--confirm", action="store_true", required=True)
    p = actions.add_parser(
        "review-writing", help="Check a local editing proposal against its sources"
    )
    p.add_argument("key")
    p.add_argument("proposal", type=Path)
    p.add_argument("--apply-verified", action="store_true")
    p.add_argument("--confirm", action="store_true")
    p = actions.add_parser(
        "apply-polish", help="Generate a new packet from a reviewed local proposal"
    )
    p.add_argument("key")
    p.add_argument("proposal", type=Path)
    p.add_argument("--confirm", action="store_true", required=True)
    p.add_argument("--expected-version", type=int)
    for name, arg in (("import", "file"), ("link", "url")):
        p = actions.add_parser(name)
        p.add_argument(arg, type=Path if name == "import" else str)
        p.add_argument(
            "--kind",
            choices=sorted(KINDS),
            default="public_link" if name == "link" else "portfolio",
        )
        p.add_argument("--source-id")
        p.add_argument("--expected-version", type=int, default=0)
    actions.add_parser("inventory")
    actions.add_parser("eligibility-profile", help="Show declared fields and their revision")
    p = actions.add_parser("set-eligibility-profile", help="Replace optional local declarations")
    p.add_argument("input", type=Path, help="Local JSON containing the fields to keep")
    p.add_argument("--expected-version", type=int, required=True)
    p.add_argument("--confirm", action="store_true", required=True)
    p.add_argument(
        "--consent", choices=("citizenship", "disability_registered"), action="append", default=[]
    )
    p = actions.add_parser(
        "assess", help="Check a stored opportunity with local owner declarations"
    )
    p.add_argument("opportunity_id")
    p = actions.add_parser("source")
    p.add_argument("source_id")
    p.add_argument("--version", type=int)
    p = actions.add_parser("propose")
    p.add_argument("source_id")
    p.add_argument("source_version", type=int)
    for field in ("subject", "field", "locator", "quote"):
        p.add_argument("--" + field, required=True)
    p.add_argument("--origin", choices=["extracted", "inferred"], default="extracted")
    p = actions.add_parser("review")
    p.add_argument("fact_id")
    p.add_argument("status", choices=["user_confirmed", "revoked"])
    p.add_argument("--expected-version", type=int, required=True)
    p = actions.add_parser(
        "inspect-conditions",
        help="Locate reviewable conditions and attachments in a local UTF-8 notice",
    )
    p.add_argument("notice", type=Path)
    p.add_argument("--source-url")
    p = actions.add_parser("inspect-form")
    p.add_argument("html", type=Path)
    for name in (
        "start",
        "prepare",
        "prepare-packet",
        "update-notice",
        "analyze",
        "select",
        "generate",
        "verify",
        "fill",
        "suggest-form",
        "ready",
        "attest-form",
        "status",
        "confirm-submission",
        "save-form",
        "resume-form",
        "review-form",
    ):
        p = actions.add_parser(name)
        if name == "prepare":
            p.add_argument(
                "key",
                nargs="?",
                help="Existing ID to resume (new IDs default to a stable notice fingerprint)",
            )
        else:
            p.add_argument("key", help="Local application ID")
        if name not in (
            "status",
            "start",
            "prepare",
            "prepare-packet",
            "review-form",
            "suggest-form",
        ):
            p.add_argument("--expected-version", type=int)
        if name in ("start", "update-notice", "prepare", "prepare-packet"):
            p.add_argument("--notice", type=Path, help="UTF-8 notice text")
            p.add_argument("--source-url")
            p.add_argument("--form-text", type=Path, help="UTF-8 application instructions")
        if name in ("start", "prepare", "prepare-packet"):
            p.add_argument("--opportunity-id")
            p.add_argument("--synthetic", action="store_true", help="Synthetic employer rehearsal")
        if name in ("generate", "prepare", "prepare-packet"):
            p.add_argument("--template", type=Path, help="Local JSON layout or DOCX style template")
        if name in ("verify", "prepare", "prepare-packet"):
            p.add_argument(
                "--eligibility-note", help="Keep a private review note about unresolved eligibility"
            )
            p.add_argument(
                "--blind-reviewed",
                action="store_true",
                help="Owner read all files against the posted blind rules",
            )
        if name in ("fill", "save-form", "resume-form", "review-form", "suggest-form"):
            p.add_argument("html", type=Path)
        if name in ("fill", "save-form"):
            p.add_argument(
                "mapping",
                type=Path,
                nargs="?",
                help="Local JSON mapping from field names to typed values",
            )
            p.add_argument("--expected-schema", required=True)
        if name == "review-form":
            p.add_argument("output", type=Path, help="New private HTML preview")
        if name == "attest-form":
            p.add_argument("--source-url", required=True)
            p.add_argument("--reviewed", action="store_true", required=True)
        if name == "confirm-submission":
            p.add_argument("--confirm", action="store_true", required=True)


def _text(path):
    if not path:
        return ""
    with path.open("rb") as file:
        data = file.read(4_000_001)
    if len(data) > 4_000_000:
        raise ValueError("Local input is too large")
    return data.decode("utf-8-sig")


def execute(chiron, token, options):
    args = vars(options)
    action = options.action
    if action == "inspect-conditions":
        from .condition_inspection import inspect_condition_file

        return inspect_condition_file(options.notice, source_url=options.source_url)
    if action == "inspect-form":
        from .application_form import discover_form

        return discover_form(_text(options.html))
    app = ApplicationCopilot(chiron, token)
    port = app.portfolio
    if action == "polish-handoff":
        from .core import json_text
        from .local_memory import _write_new

        record = app.polish_handoff(
            options.key, kinds=options.kind or ["cover_letter"], question_ids=options.question
        )
        _write_new(options.output, json_text(record) + "\n")
        return {
            "handoff": str(options.output),
            "base_sha256": record["base_sha256"],
            "phrases": len(record["phrases"]),
        }
    if action == "writing-request":
        from .adaptive_writing import writing_request
        from .core import json_text
        from .local_memory import _write_new

        request = writing_request(
            app,
            options.key,
            kinds=options.kind,
            available_skills=options.skill or [],
            confirmed=options.confirm,
            question_ids=options.question,
        )
        _write_new(options.output, json_text(request) + "\n")
        return {
            "handoff": str(options.output),
            "mode": request["mode"],
            "routes": request["routes"],
        }
    if action == "review-writing":
        from .adaptive_writing import review_writing

        return review_writing(
            app,
            options.key,
            json.loads(_text(options.proposal)),
            apply_verified=options.apply_verified,
            confirmed=options.confirm,
        )
    if action == "apply-polish":
        return app.apply_polish(
            options.key,
            json.loads(_text(options.proposal)),
            confirmed=options.confirm,
            expected_version=options.expected_version,
        )
    if action == "eligibility-profile":
        return app.memory.eligibility_context(token)
    if action == "set-eligibility-profile":
        return app.memory.put_eligibility_context(
            token,
            json.loads(_text(options.input)),
            expected_version=options.expected_version,
            confirmed=options.confirm,
            consent_fields=options.consent,
        )
    if action == "assess":
        return chiron.verify_eligibility(token, options.opportunity_id, use_owner_context=True)
    if action in ("import", "link"):
        kwargs = {k: args[k] for k in ("kind", "source_id", "expected_version")}
        return (
            port.import_file(token, options.file, **kwargs)
            if action == "import"
            else port.import_link(token, options.url, **kwargs)
        )
    if action == "source":
        return port.source(token, options.source_id, options.version)
    if action == "inventory":
        return port.inventory(token)
    if action == "review":
        return port.review_fact(
            token, options.fact_id, status=options.status, expected_version=options.expected_version
        )
    if action == "propose":
        return port.propose_fact(
            token,
            options.source_id,
            options.source_version,
            **{k: args[k] for k in ("field", "subject", "locator", "quote", "origin")},
        )
    key = options.key
    revision = {"expected_version": args.get("expected_version")}
    if action in ("start", "update-notice", "prepare", "prepare-packet"):
        kw = {"source_url": options.source_url, "form_text": _text(options.form_text)}
        if action in {"prepare", "prepare-packet"}:
            from .application_workflow import prepare_application

            result = prepare_application(
                app,
                key,
                notice_text=_text(options.notice),
                **kw,
                opportunity_id=options.opportunity_id,
                synthetic=options.synthetic,
                template=options.template,
                eligibility_note=options.eligibility_note,
                blind_reviewed=options.blind_reviewed,
            )
            if action == "prepare-packet":
                # Keep the original owner CLI's detailed application return contract.
                return app.status(result["id"]) | {
                    "review_file": result["review_file"],
                    "workflow_issues": result["issues"],
                }
            return result
        if action == "start":
            return app.start(
                key,
                _text(options.notice),
                **kw,
                synthetic=options.synthetic,
                opportunity_id=options.opportunity_id,
            )
        return app.update_notice(key, _text(options.notice), **kw, **revision)
    if action == "generate":
        return app.generate(
            key,
            template=options.template,
            **revision,
        )
    if action == "verify":
        return app.verify(
            key,
            eligibility_note=options.eligibility_note,
            blind_reviewed=options.blind_reviewed,
            **revision,
        )
    if action == "suggest-form":
        return app.suggest_form(key, _text(options.html))
    if action in ("fill", "save-form"):
        command = app.fill if action == "fill" else app.save_form
        return command(
            key,
            _text(options.html),
            json.loads(_text(options.mapping)) if options.mapping else None,
            expected_schema=options.expected_schema,
            **revision,
        )
    if action == "resume-form":
        return app.resume_form(key, _text(options.html), **revision)
    if action == "review-form":
        return app.review_form(key, _text(options.html), options.output)
    if action == "attest-form":
        return app.attest_form(
            key, source_url=options.source_url, reviewed=options.reviewed, **revision
        )
    if action == "confirm-submission":
        return app.confirm_submission(key, confirmed=options.confirm, **revision)
    if action == "status":
        return app.status(key)
    if action in {"analyze", "select", "ready"}:
        return getattr(app, action)(key, **revision)
    raise ChironError("UNKNOWN_ACTION", "Unknown copilot action")
