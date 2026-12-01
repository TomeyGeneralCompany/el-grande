"""
Email rendering for a controller-released Qwen sequence.

The stored sequence contains deterministic website evidence, controller
assessment, and a gate checklist. Every send revalidates that full packet;
there is no manual per-message approval state.
"""

import html as html_lib
import json
import re
from pathlib import Path

from config import OUTREACH_IDENTITY

_FORMAL_VERTICALS = {"insurance", "law_pi"}
_REPLY_NOTE_FORMAL = ("If now isn't the right time, reply UNSUBSCRIBE and "
                      "we'll take you off our list right away.")

_HTML_TEMPLATE_PATH = Path(__file__).with_name("email_template.html")
_html_template_cache: str | None = None


def _footer_note(service_fit) -> str:
    return (_REPLY_NOTE_FORMAL if service_fit in _FORMAL_VERTICALS
            else OUTREACH_IDENTITY["reply_note"])


def _load(lead: dict) -> dict | None:
    raw = lead.get("llm_emails")
    if not raw:
        return None
    try:
        data = json.loads(raw)
        checklist = data.get("gate_checklist") or {}
        required = ("evidence_quotes_verified", "all_three_emails_have_greeting",
                    "all_three_emails_have_closing_thanks",
                    "all_three_identify_business_and_services",
                    "all_three_have_researched_service_benefit",
                    "all_three_invite_contact",
                    "all_paragraphs_passed_sequential_gate")
        if data.get("version") != 5 or data.get("gates_passed") is not True:
            return None
        if not all(checklist.get(name) is True for name in required):
            return None
        steps = data.get("steps") or []
        required_sections = ("greeting", "business_intro", "research_intro",
                             "tailored_benefit", "invitation", "closing")
        if len(steps) != 3 or any(
            not isinstance(step, dict)
            or not isinstance(step.get("sections"), dict)
            or any(section not in step["sections"] for section in required_sections)
            for step in steps
        ):
            return None
        if lead.get("email_gate_status") != "passed":
            return None
        from enrichment.llm_writer import validate_saved_draft
        if not validate_saved_draft(lead, data, lead.get("website_text") or ""):
            return None
        return data
    except (json.JSONDecodeError, AttributeError, TypeError):
        return None


def has_generated(lead: dict) -> bool:
    """True when this lead has a validated LLM-written sequence to send."""
    return _load(lead) is not None


def render_email(service_fit, step: int, lead: dict):
    """(subject, text_body, html_body) for one step — or None if this lead
    has no generated sequence yet (caller skips, never substitutes copy)."""
    data = _load(lead)
    if data is None:
        return None
    step_data = data["steps"][min(step, 2)]

    greeting = step_data["sections"]["greeting"]
    body_core = step_data["body"]

    text = (f"{greeting}\n\n{body_core}\n\n"
            f"{OUTREACH_IDENTITY['from_name']}\n"
            f"{OUTREACH_IDENTITY['title']}, {OUTREACH_IDENTITY['business_name']}\n\n"
            f"{_footer_note(service_fit)}")
    html = _render_html(greeting, step_data["body"],
                        _footer_note(service_fit))
    return step_data["subject"], text, html


def _link_contact_details(escaped_text: str) -> str:
    """Link only configured phone, public email, and website values."""
    website = str(OUTREACH_IDENTITY.get("website") or "").strip()
    if website:
        href = website if website.lower().startswith(("https://", "http://")) else "https://" + website
        href = href.rstrip("/")
        visible = html_lib.escape(href, quote=True)
        escaped_text = escaped_text.replace(
            visible, f'<a href="{visible}">{visible}</a>')
    email = str(OUTREACH_IDENTITY.get("email") or "").strip()
    if email:
        visible = html_lib.escape(email, quote=True)
        target = html_lib.escape("mailto:" + email, quote=True)
        escaped_text = escaped_text.replace(
            visible, f'<a href="{target}">{visible}</a>')
    phone = str(OUTREACH_IDENTITY.get("phone") or "").strip()
    digits = re.sub(r"\D", "", phone)
    if digits:
        visible = html_lib.escape(phone, quote=True)
        prefix = "+" if phone.startswith("+") else ""
        target = html_lib.escape("tel:" + prefix + digits, quote=True)
        escaped_text = escaped_text.replace(
            visible, f'<a href="{target}">{visible}</a>')
    return escaped_text


def _render_html(greeting: str, body_raw: str, note: str) -> str:
    """Fill the minimal HTML wrapper. All generated copy is HTML-escaped."""
    global _html_template_cache
    if _html_template_cache is None:
        _html_template_cache = _HTML_TEMPLATE_PATH.read_text(encoding="utf-8")

    paragraphs = []
    for para in body_raw.split("\n"):
        para = para.strip()
        if not para:
            continue
        safe = _link_contact_details(html_lib.escape(para))
        paragraphs.append(
            f'<p style="margin:0 0 16px 0;line-height:1.6;">{safe}</p>')

    from sequencer import mailer
    biz_escaped = html_lib.escape(OUTREACH_IDENTITY["business_name"], quote=True)
    if mailer._resolve_logo() is not None:
        logo_block = (
            '<p style="margin:12px 0 0 0;">'
            f'<img src="cid:all-by-devoll-logo" alt="{biz_escaped} logo" width="150" '
            'style="display:block;width:150px;height:auto;border:0;"/>'
            '</p>'
        )
    else:
        logo_block = ""

    return (_html_template_cache
            .replace("{greeting}", html_lib.escape(greeting))
            .replace("{paragraphs}", "\n".join(paragraphs))
            .replace("{from_name}", html_lib.escape(OUTREACH_IDENTITY["from_name"]))
            .replace("{title}", html_lib.escape(OUTREACH_IDENTITY["title"]))
            .replace("{business_name}", html_lib.escape(OUTREACH_IDENTITY["business_name"]))
            .replace("{website}", html_lib.escape(OUTREACH_IDENTITY["website"]))
            .replace("{logo_block}", logo_block)
            .replace("{reply_note}", html_lib.escape(note)))
