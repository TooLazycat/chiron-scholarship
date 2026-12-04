"""Map a saved, single-form HTML snapshot into an isolated browser for manual review."""

import base64
import hashlib
import io
import json
import mimetypes
import re
import time
import zipfile
from html import escape
from html.parser import HTMLParser
from pathlib import Path

_CONTROLS = {"input", "textarea", "select", "button"}
_TEXT = {"text", "email", "tel", "url", "search", "textarea", "number", "date"}
_MANUAL_TYPES = {"password", "submit", "image", "button", "reset"}
_MANUAL_LABEL = re.compile(
    r"(?<!활)동의|개인정보\s*제공|서명|서약|법적\s*확인|사실.{0,8}(확인|인정)|본인\s*인증|제출\s*확인|"
    r"인증\s*번호|비밀\s*번호|캡[차챠]|consent|agree|attest|certif(?:y|ication of accuracy)|"
    r"declar(?:e|ation)|signature|sign.?off|legal|captcha|password|one.time.code|submit",
    re.IGNORECASE,
)
_MAX_FILE = 20 * 1024 * 1024
_ALLOWED_FILES = {".txt", ".md", ".pdf", ".docx"}


class _FormParser(HTMLParser):
    """Record only declarative controls. No HTML-provided instructions are executed."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms = 0
        self.inside = False
        self.fields = []
        self.labels = []
        self.label = None
        self.select = None
        self.option = None
        self.disabled_optgroup = False
        self.issues = []
        self.fieldsets = []
        self.legend = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.forms += 1
            self.inside = True
            return
        if tag == "meta" and str(attrs.get("http-equiv", "")).lower() == "refresh":
            self.issues.append("active_navigation")
        if tag in {"frame", "iframe", "object", "embed", "base"}:
            self.issues.append("unsupported_embedded_content")
        if tag == "label":
            self.label = {"for": attrs.get("for"), "text": [], "fields": []}
            self.labels.append(self.label)
        if not self.inside:
            if "form" in attrs and tag in _CONTROLS:
                self.issues.append("external_form_control")
            return
        if tag == "fieldset":
            self.fieldsets.append(
                {"text": [], "disabled": "disabled" in attrs, "step": attrs.get("data-chiron-step")}
            )
        elif tag == "legend":
            self.legend = True
        elif tag in _CONTROLS:
            kind = (attrs.get("type") or "text").lower() if tag == "input" else tag
            key = attrs.get("name") or attrs.get("id") or ""
            control = {
                "key": key,
                "kind": kind,
                "id": attrs.get("id") or "",
                "label": attrs.get("aria-label") or attrs.get("placeholder") or "",
                "required": "required" in attrs or attrs.get("aria-required") == "true",
                "accept": attrs.get("accept") or "",
                "options": [],
                "option_labels": [],
                "maxlength": attrs.get("maxlength"),
                "max_bytes": attrs.get("data-max-bytes"),
                "step": next((g["step"] for g in reversed(self.fieldsets) if g["step"]), "1"),
                "when": attrs.get("data-chiron-when"),
                "equals": attrs.get("data-chiron-equals"),
                "mode": "fill",
                "_groups": list(self.fieldsets),
                "_hints": " ".join(
                    str(attrs.get(k) or "")
                    for k in ("autocomplete", "title", "placeholder", "aria-label")
                ),
            }
            if (
                "disabled" in attrs
                or "readonly" in attrs
                or kind == "hidden"
                or any(group["disabled"] for group in self.fieldsets)
            ):
                control["mode"] = "ignored"
            elif kind in _MANUAL_TYPES:
                control["mode"] = "manual"
            elif kind not in _TEXT | {"select", "file"} or "multiple" in attrs:
                control["mode"] = "unsupported"
            if "form" in attrs or "aria-labelledby" in attrs or "aria-describedby" in attrs:
                control["mode"] = "unsupported"
            if self.label:
                self.label["fields"].append(control)
            self.fields.append(control)
            if tag == "select":
                self.select = control
                self.disabled_optgroup = False
        elif tag == "optgroup" and self.select is not None:
            self._finish_option()
            self.disabled_optgroup = "disabled" in attrs
        elif tag == "option" and self.select is not None:
            self._finish_option()
            self.option = {
                "value": attrs.get("value"),
                "label": attrs.get("label"),
                "text": [],
                "disabled": self.disabled_optgroup
                or "disabled" in attrs
                or "hidden" in attrs
                or attrs.get("aria-disabled") == "true",
            }

    def _finish_option(self):
        option = self.option
        if option is not None and not option["disabled"]:
            text = " ".join("".join(option["text"]).split())
            value = option["value"] if option["value"] is not None else text
            self.select["options"].append(value)
            self.select["option_labels"].append({"value": value, "label": option["label"] or text})
        self.option = None

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False
        elif tag == "label":
            self.label = None
        elif tag == "fieldset" and self.fieldsets:
            self.fieldsets.pop()
        elif tag == "legend":
            self.legend = False
        elif tag == "option":
            self._finish_option()
        elif tag == "optgroup":
            self._finish_option()
            self.disabled_optgroup = False
        elif tag == "select":
            self._finish_option()
            self.select = None
            self.disabled_optgroup = False

    def handle_data(self, data):
        if self.label is not None and self.select is None:
            self.label["text"].append(data)
        if self.legend and self.fieldsets:
            self.fieldsets[-1]["text"].append(data)
        if self.option is not None:
            self.option["text"].append(data)


def discover_form(html: str) -> dict:
    """Return a snapshot fingerprint and stable mappings. A changed snapshot needs review."""
    raw = html.encode("utf-8")
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("HTML snapshot exceeds 2 MiB")
    parser = _FormParser()
    parser.feed(html)
    parser.close()
    issues = parser.issues
    if parser.forms != 1 or not parser.fields:
        issues.append("single_populated_form_required")
    seen = set()
    for index, field in enumerate(parser.fields):
        key = field["key"]
        labels = [
            " ".join(label["text"]).strip()
            for label in parser.labels
            if (label["for"] and label["for"] == field["id"])
            or any(item is field for item in label["fields"])
        ]
        groups = [" ".join(group["text"]) for group in field.pop("_groups")]
        field["control_label"] = " ".join(" ".join(filter(None, [*labels, field["label"]])).split())
        field["label"] = " ".join(" ".join([*groups, field["control_label"]]).split())
        hints = " ".join((key, field["id"], field["label"], field.pop("_hints")))
        if _MANUAL_LABEL.search(hints) and field["mode"] != "ignored":
            field["mode"] = "manual"
        if field["mode"] == "fill" and not key:
            field["mode"] = "unsupported"
        if not key:
            field["key"] = f"@control-{index + 1}"
        if field["key"] in seen:
            # Leave native radio groups to the user. A writable duplicate is ambiguous.
            others = [f for f in parser.fields[:index] if f["key"] == field["key"]]
            if not (field["kind"] == "radio" and all(f["kind"] == "radio" for f in others)):
                issues.append(f"duplicate_key:{field['key']}")
        if field["when"] is not None or field["equals"] is not None:
            parents = [f for f in parser.fields[:index] if f["key"] == field["when"]]
            if (
                len(parents) != 1
                or parents[0]["mode"] != "fill"
                or parents[0]["kind"] != "select"
                or parents[0].get("when") is not None
                or field["equals"] not in parents[0]["options"]
            ):
                issues.append(f"unsupported_condition:{field['key']}")
        seen.add(field["key"])
    return {
        "schema_sha256": hashlib.sha256(raw).hexdigest(),
        "fields": parser.fields,
        "manual_fields": sorted({f["key"] for f in parser.fields if f["mode"] == "manual"}),
        "issues": sorted(set(issues)),
    }


def _upload(path: Path, root: Path, field: dict) -> dict:
    root = root.resolve(strict=True)
    path = path if path.is_absolute() else root / path
    path = path.resolve(strict=True)
    if (
        not path.is_relative_to(root)
        or not path.is_file()
        or path.suffix.lower() not in _ALLOWED_FILES
    ):
        raise ValueError("attachment_scope")
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    accepts = [s.strip().lower() for s in field["accept"].split(",") if s.strip()]
    if accepts and not any(
        a == path.suffix.lower() or a == mime or (a.endswith("/*") and mime.startswith(a[:-1]))
        for a in accepts
    ):
        raise ValueError("attachment_type")
    max_bytes = min(int(field["max_bytes"]), _MAX_FILE) if field["max_bytes"] else _MAX_FILE
    if path.stat().st_size > max_bytes or max_bytes < 0:
        raise ValueError("attachment_size")
    with path.open("rb") as stream:
        data = stream.read(max_bytes + 1)
    if not data or len(data) > max_bytes:
        raise ValueError("attachment_size")
    suffix = path.suffix.lower()
    if suffix == ".pdf" and not (data.startswith(b"%PDF-") and b"%%EOF" in data[-2048:]):
        raise ValueError("attachment_type")
    if suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if not {"[Content_Types].xml", "word/document.xml"}.issubset(archive.namelist()):
                    raise ValueError("attachment_type")
        except zipfile.BadZipFile as error:
            raise ValueError("attachment_type") from error
    if suffix in {".txt", ".md"}:
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError("attachment_type") from error
        if b"\0" in data:
            raise ValueError("attachment_type")
    return {"name": path.name, "mimeType": mime, "buffer": data}


def _map(schema, values, attachments, attachment_root, *, partial=False):
    inputs = {}
    uploads = {}
    issues = list(schema["issues"])
    for key in sorted(set(values) | set(attachments)):
        if not any(f["key"] == key and f["mode"] == "fill" for f in schema["fields"]):
            issues.append(f"unmapped_or_protected:{key}")
    for field in schema["fields"]:
        key = field["key"]
        if field["when"] is not None and values.get(field["when"]) != field["equals"]:
            if key in values or key in attachments:
                issues.append(f"inactive_field:{key}")
            continue
        if field["mode"] != "fill":
            if field["mode"] == "unsupported" and field["required"]:
                issues.append(f"unsupported_required:{key}")
            continue
        if key in values and key in attachments:
            issues.append(f"mapping_type:{key}")
        elif field["kind"] == "file" and key in attachments:
            try:
                uploads[key] = _upload(Path(attachments[key]), Path(attachment_root), field)
            except (ValueError, OSError, TypeError) as error:
                code = str(error)
                if code not in {"attachment_scope", "attachment_type", "attachment_size"}:
                    code = "attachment_unavailable"
                issues.append(f"{code}:{key}")
        elif field["kind"] != "file" and key in values:
            value = values[key]
            if not isinstance(value, str) or not value.strip():
                issues.append(f"empty_value:{key}")
            elif field["kind"] == "select" and value not in field["options"]:
                issues.append(f"invalid_choice:{key}")
            elif (
                field["maxlength"]
                and field["maxlength"].isdigit()
                and len(value.encode("utf-16-le")) // 2 > int(field["maxlength"])
            ):
                issues.append(f"length_limit:{key}")
            else:
                inputs[key] = value
        elif key in attachments or key in values:
            issues.append(f"mapping_type:{key}")
        elif field["required"] and not partial:
            issues.append(f"missing_required:{key}")
    return inputs, uploads, issues


def fill_local_form(
    html: str,
    values: dict,
    attachments: dict,
    *,
    expected_schema: str,
    attachment_root: Path,
    executable_path: str | None = None,
    browser_engine: str = "chromium",
) -> dict:
    """Replay approved mappings on a fresh offline snapshot and reread native browser values.

    The receipt omits submitted values and local paths. To resume, pass the saved
    schema hash and current reviewed inputs again. No live browser or URL is accepted.
    """
    schema = discover_form(html)
    report = {
        "status": "VERIFICATION_REQUIRED",
        "mode": "offline_snapshot",
        "schema_sha256": schema["schema_sha256"],
        "manual_fields": schema["manual_fields"],
        "verified_fields": [],
        "verified_steps": [],
        "issues": [],
        "submission_attempts": 0,
    }
    if expected_schema != schema["schema_sha256"]:
        report["issues"] = ["schema_changed"]
        return report
    inputs, uploads, issues = _map(schema, values, attachments, attachment_root)
    report["issues"] = issues
    if issues:
        return report
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        report["issues"].append("browser_extra_required")
        return report
    try:
        with sync_playwright() as driver:
            if browser_engine not in {"chromium", "firefox", "webkit"}:
                raise ValueError("Unknown browser engine")
            browser_type = getattr(driver, browser_engine)
            options = {"chromium_sandbox": True} if browser_engine == "chromium" else {}
            browser = browser_type.launch(executable_path=executable_path, **options)
            try:
                report["browser"] = {"engine": browser_engine, "version": browser.version}
                context = browser.new_context(
                    offline=True,
                    java_script_enabled=False,
                    accept_downloads=False,
                    service_workers="block",
                )
                context.route("**/*", lambda route: route.abort())
                page = context.new_page()
                page.set_default_timeout(4000)
                _fill_page(page, html, schema, inputs, uploads, report)
            finally:
                browser.close()
    except Error:
        report["issues"].append("browser_execution_failed")
    if not report["issues"]:
        report["status"] = "FORM_FILLED"
        report["input_sha256"] = _input_hash(inputs, uploads)
        report["verified_steps"] = list(
            dict.fromkeys(
                f["step"] for f in schema["fields"] if f["key"] in report["verified_fields"]
            )
        )
    return report


def _fill_page(page, html, schema, inputs, uploads, report):
    policy = "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'"
    page.set_content(f'<meta http-equiv="Content-Security-Policy" content="{policy}">' + html)
    page.evaluate("""() => {
        window.__chironSubmitAttempts = 0;
        document.addEventListener('submit', event => {
            ++window.__chironSubmitAttempts;
            event.preventDefault();
        }, true);
    }""")
    controls = page.locator("form input, form textarea, form select, form button")
    if controls.count() != len(schema["fields"]):
        report["issues"].append("rendered_schema_changed")
        return
    protected = [i for i, f in enumerate(schema["fields"]) if f["mode"] == "manual"]

    def protected_state():
        return [
            controls.nth(i).evaluate("el => [el.value, Boolean(el.checked)]") for i in protected
        ]

    before = protected_state()
    for i, field in enumerate(schema["fields"]):
        key = field["key"]
        if key not in inputs and key not in uploads:
            continue
        element = controls.nth(i)
        # Only the adapter interprets step/conditional attributes; page scripts stay disabled.
        page.evaluate(
            """step => {
            for (const group of document.querySelectorAll('form fieldset[data-chiron-step]')) {
                group.hidden = group.dataset.chironStep !== step;
            }
            const form = document.forms[0];
            for (const child of form.querySelectorAll('[data-chiron-when]')) {
                const parent = form.elements.namedItem(child.dataset.chironWhen);
                child.hidden = !parent || parent.value !== child.dataset.chironEquals;
            }
        }""",
            field["step"],
        )
        identity = element.evaluate("""el => ({
            key: el.name || el.id, kind: el.tagName === 'INPUT' ? el.type : el.tagName.toLowerCase()
        })""")
        if identity != {"key": key, "kind": field["kind"]} or not element.is_visible():
            report["issues"].append(f"rendered_schema_changed:{key}")
            return
        if key in uploads:
            element.set_input_files(uploads[key])
        elif field["kind"] == "select":
            element.select_option(value=inputs[key])
        else:
            element.fill(inputs[key])
    # Read the whole page after all writes so a later change cannot escape the check.
    for i, field in enumerate(schema["fields"]):
        key = field["key"]
        if key not in inputs and key not in uploads:
            continue
        element = controls.nth(i)
        if key in uploads:
            # Page callbacks are disabled. The browser still services FileReader I/O;
            # poll its native state through the driver with a fixed deadline.
            element.evaluate("""el => {
                window.__chironReader = null;
                if (el.files.length === 1) {
                    const reader = new FileReader();
                    window.__chironReader = reader;
                    reader.readAsDataURL(el.files[0]);
                }
            }""")
            deadline = time.monotonic() + 5
            while not page.evaluate(
                "() => !window.__chironReader || window.__chironReader.readyState === 2"
            ):
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            observed = element.evaluate("""el => {
                const reader = window.__chironReader;
                if (!reader || reader.error || typeof reader.result !== 'string') return null;
                return [el.files[0].name, reader.result.split(',')[1]];
            }""")
            correct = bool(
                observed
                and observed[0] == uploads[key]["name"]
                and base64.b64decode(observed[1]) == uploads[key]["buffer"]
            )
        else:
            correct = element.input_value() == inputs[key]
        if not correct or not element.evaluate("el => el.validity.valid"):
            report["issues"].append(f"readback_mismatch:{key}")
        else:
            report["verified_fields"].append(key)
    report["review_step"] = schema["fields"][-1]["step"]
    page.evaluate(
        """step => {
        for (const group of document.querySelectorAll('form fieldset[data-chiron-step]')) {
            group.hidden = group.dataset.chironStep !== step;
        }
    }""",
        report["review_step"],
    )
    report["manual_fields_unchanged"] = protected_state() == before
    if not report["manual_fields_unchanged"]:
        report["issues"].append("protected_control_changed")
    report["submission_attempts"] = page.evaluate("() => window.__chironSubmitAttempts")
    if report["submission_attempts"] or page.url != "about:blank":
        report["issues"].append("unexpected_submission_or_navigation")


def _attachment_summary(uploads):
    return {
        key: {"name": item["name"], "sha256": hashlib.sha256(item["buffer"]).hexdigest()}
        for key, item in uploads.items()
    }


def _input_hash(inputs, uploads):
    body = json.dumps([inputs, _attachment_summary(uploads)], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


def make_form_draft(html, values, attachments, *, attachment_root: Path) -> dict:
    """Prepare a private, JSON-serializable draft. The caller stores it in owner-only storage."""
    root = Path(attachment_root).resolve(strict=True)
    schema = discover_form(html)
    inputs, uploads, issues = _map(schema, values, attachments, root, partial=True)
    if issues:
        raise ValueError(", ".join(issues))
    relative = {}
    for key, item in _attachment_summary(uploads).items():
        relative[key] = {
            "path": (root / Path(attachments[key])).resolve().relative_to(root).as_posix(),
            "sha256": item["sha256"],
        }
    return {
        "version": 1,
        "schema_sha256": schema["schema_sha256"],
        "values": inputs,
        "attachments": relative,
        "input_sha256": _input_hash(inputs, uploads),
    }


def resume_local_form(html, draft: dict, *, attachment_root: Path, **browser_options) -> dict:
    """Reopen reviewed input values and refuse changed snapshots, mappings or attachments."""
    schema = discover_form(html)
    error = {
        "status": "VERIFICATION_REQUIRED",
        "mode": "offline_snapshot",
        "schema_sha256": schema["schema_sha256"],
        "verified_fields": [],
        "verified_steps": [],
        "issues": ["draft_changed"],
        "manual_fields": schema["manual_fields"],
        "submission_attempts": 0,
    }
    if draft.get("schema_sha256") != schema["schema_sha256"]:
        error["issues"] = ["schema_changed"]
        return error
    try:
        paths = {key: item["path"] for key, item in draft["attachments"].items()}
        current = make_form_draft(html, draft["values"], paths, attachment_root=attachment_root)
        if current != draft:
            return error
    except (TypeError, KeyError, ValueError, AttributeError, OSError):
        return error
    return fill_local_form(
        html,
        current["values"],
        paths,
        expected_schema=current["schema_sha256"],
        attachment_root=attachment_root,
        **browser_options,
    )


def review_form(html, values, attachments, receipt, *, attachment_root: Path) -> str:
    """Create an escaped, read-only user review of the exact reread bytes and values."""
    schema = discover_form(html)
    inputs, uploads, issues = _map(schema, values, attachments, attachment_root)
    if (
        issues
        or receipt.get("status") != "FORM_FILLED"
        or receipt.get("issues")
        or receipt.get("schema_sha256") != schema["schema_sha256"]
        or receipt.get("input_sha256") != _input_hash(inputs, uploads)
        or set(receipt.get("verified_fields", [])) != set(inputs) | set(uploads)
        or receipt.get("submission_attempts") != 0
        or receipt.get("manual_fields_unchanged") is not True
    ):
        raise ValueError("Verified inputs changed; fill again before review")
    rows = []
    for field in schema["fields"]:
        key = field["key"]
        label = escape(field["label"] or key)
        if key in inputs:
            rows.append(f"<dt>{label}</dt><dd><pre>{escape(inputs[key])}</pre></dd>")
        elif key in uploads:
            rows.append(f"<dt>{label}</dt><dd>{escape(uploads[key]['name'])}</dd>")
        elif field["mode"] == "manual":
            rows.append(f"<dt>{label}</dt><dd>사용자 직접 처리</dd>")
    return (
        '<!doctype html><html lang="ko"><meta charset="utf-8">'
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'">"""
        "<title>지원 양식 검토</title><main><h1>지원 양식 검토</h1>"
        "<p>로컬 양식에서 다시 읽은 입력값입니다. 첨부 항목에는 파일 이름이 표시됩니다.</p>"
        f"<dl>{''.join(rows)}</dl></main></html>"
    )
