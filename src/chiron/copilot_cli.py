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
    p = actions.add_parser("inspect-form")
    p.add_argument("html", type=Path)
    for name in (
        "start",
        "prepare-packet",
        "update-notice",
        "analyze",
        "select",
        "generate",
        "verify",
        "fill",
        "ready",
        "attest-form",
        "status",
        "confirm-submission",
        "save-form",
        "resume-form",
        "review-form",
    ):
        p = actions.add_parser(name)
        p.add_argument("key", help="Local application ID")
        if name not in ("status", "start", "prepare-packet", "review-form"):
            p.add_argument("--expected-version", type=int)
        if name in ("start", "update-notice", "prepare-packet"):
            p.add_argument("--notice", type=Path, help="UTF-8 notice text")
            p.add_argument("--source-url")
            p.add_argument("--form-text", type=Path, help="UTF-8 application instructions")
        if name in ("start", "prepare-packet"):
            p.add_argument("--opportunity-id")
            p.add_argument("--synthetic", action="store_true", help="Synthetic employer rehearsal")
        if name in ("generate", "prepare-packet"):
            p.add_argument("--template", type=Path, help="Local JSON layout or DOCX style template")
        if name in ("verify", "prepare-packet"):
            p.add_argument(
                "--eligibility-note", help="Owner's verification of unresolved eligibility"
            )
            p.add_argument(
                "--blind-reviewed",
                action="store_true",
                help="Owner read all files against the posted blind rules",
            )
        if name in ("fill", "save-form", "resume-form", "review-form"):
            p.add_argument("html", type=Path)
        if name in ("fill", "save-form"):
            p.add_argument(
                "mapping", type=Path, help="Local JSON mapping from field names to typed values"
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
    if action == "inspect-form":
        from .application_form import discover_form

        return discover_form(_text(options.html))
    app = ApplicationCopilot(chiron, token)
    port = app.portfolio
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
    if action in ("start", "update-notice", "prepare-packet"):
        kw = {"source_url": options.source_url, "form_text": _text(options.form_text)}
        if action == "prepare-packet":
            app.start(
                key,
                _text(options.notice),
                **kw,
                synthetic=options.synthetic,
                opportunity_id=options.opportunity_id,
            )
            app.analyze(key)
            app.select(key)
            app.generate(key, template=options.template)
            return app.verify(
                key,
                eligibility_note=options.eligibility_note,
                blind_reviewed=options.blind_reviewed,
            )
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
    if action in ("fill", "save-form"):
        command = app.fill if action == "fill" else app.save_form
        return command(
            key,
            _text(options.html),
            json.loads(_text(options.mapping)),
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
