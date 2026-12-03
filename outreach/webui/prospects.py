"""Local screen for the installed Manistee County starter contact list."""
import html
import os
import json
import base64
import hashlib
import imaplib
import re
import time
from ipaddress import ip_address
from urllib.parse import urlsplit

from flask import Blueprint, Response, jsonify, request

from config import IMAP, SMTP, TEST_SEND_ADDRESS

from enrichment import llm_writer
from enrichment.harvester import harvest_site
from sequencer import mailer, templates
from storage import store

bp = Blueprint("prospects", __name__)

_NAV_CSS = (
    ".eg-nav{background:#0f1917;border-bottom:2px solid #e09915;padding:10px 20px;"
    "display:flex;flex-wrap:wrap;gap:14px;align-items:center;font-size:14px}"
    ".eg-nav strong{color:#f5c25b;letter-spacing:.04em;margin-right:8px}"
    ".eg-nav a{color:#d8ece6;text-decoration:none;padding:5px 10px;border-radius:6px}"
    ".eg-nav a:hover,.eg-nav a.active{background:#1c322e;color:#ffffff}"
)


def _nav_bar(active: str) -> str:
    links = [
        ("dashboard", "http://127.0.0.1:8765/", "← Dashboard"),
        ("prospects", "/prospects", "Prospects"),
        ("dialer", "/dialer", "Power Dialer"),
        ("drafts", "/email-drafts", "Email Drafts"),
        ("outreach", "/outreach", "Campaigns"),
        ("terminal", "/terminal", "Run Log"),
        ("setup", "http://127.0.0.1:8765/setup", "Setup Wizard"),
        ("templates", "http://127.0.0.1:8765/settings/templates", "Email Templates"),
        ("settings", "http://127.0.0.1:8765/settings", "Settings"),
    ]
    items = "".join(
        f'<a href="{href}"' + (' class="active"' if key == active else "") + f">{label}</a>"
        for key, href, label in links
    )
    return f'<nav class="eg-nav" aria-label="El Grande navigation"><strong>EL GRANDE</strong>{items}</nav>'


def _business_label() -> str:
    return str(llm_writer.OUTREACH_IDENTITY.get("business_name") or "your business").strip()


def _prospects_heading() -> str:
    loc = str(os.environ.get("OUTREACH_LOCATION") or "").strip()
    return f"{loc} prospects" if loc else "Business prospects"



@bp.route("/email-drafts")
def email_drafts_page():
    with store.connect() as conn:
        cur = conn.execute(
            """SELECT place_key,name,email,category,website,website_text,
                      llm_emails,email_gate_status
               FROM leads WHERE llm_emails IS NOT NULL ORDER BY name"""
        )
        columns = [d[0] for d in cur.description]
        rows = [dict(zip(columns, row)) for row in cur.fetchall()]
    cards = "".join(_draft_card(row) for row in rows)
    if not cards:
        cards = "<section>No Qwen sequences yet. Prepare the saved prospect emails to run the controller gates.</section>"
    biz = html.escape(_business_label())
    return Response("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Qwen controller gates | El Grande</title><style>
body{margin:0;background:#101512;color:#edf5f0;font:15px/1.55 system-ui,sans-serif}
""" + _NAV_CSS + """
header,main{max-width:1100px;margin:auto;padding:22px}header{background:#164c48}
a{color:#71ddd0}section,.draft{background:#1a2521;border:1px solid #33463f;
border-radius:12px;padding:18px;margin:16px 0}h1,h2,h3{line-height:1.2}
.muted{color:#bed0c7;font-size:13px}.email{background:#fff;color:#111;
border-radius:8px;padding:18px;margin:12px 0;max-width:650px}
.email p{white-space:pre-wrap;margin:0 0 14px}.pass{color:#78e0a7}
.status{font-weight:700}
</style>""" + _nav_bar("drafts") + """<header><h1>Qwen controller gates</h1>
<p>The controller assesses source facts and service fit, then fills your configured template with the
greeting, sender introduction, """ + biz + """ service summary, research transition, contact invitation,
closing thanks, and signature. Qwen receives only the bounded packet and writes the
business-specific service-benefit paragraph. Each section must pass in order. A complete sequence enters the automatic send queue;
there is no per-message approval step. Sending still follows your mailbox setup, campaign switch,
daily cap, reply pause, and opt-out rules.</p>
<a href="/prospects">Back to prospects</a></header><main>"""+cards+"""</main></html>""",
                    mimetype="text/html")


def _draft_card(row):
    esc = lambda value: html.escape(str(value or ""), quote=True)
    try:
        draft = json.loads(row.get("llm_emails") or "")
    except (json.JSONDecodeError, TypeError):
        return "<section>Blocked: the saved sequence is not valid JSON.</section>"
    gates = draft.get("gate_checklist") or {}
    names = (
        ("evidence_quotes_verified", "Research quotes match saved website text"),
        ("all_three_emails_have_greeting", "All three emails have a polite greeting"),
        ("all_three_emails_have_closing_thanks", "All three thank the reader and close politely"),
        ("all_three_identify_business_and_services", f"All three identify {_business_label()} and its services"),
        ("all_three_have_researched_service_benefit", "All three connect a service to this business"),
        ("all_three_invite_contact", "All three invite the reader to contact us"),
        ("all_paragraphs_passed_sequential_gate", "Every paragraph passed its stage gate"),
    )
    checklist = "".join(
        '<li class="pass">✓ '+label+"</li>" if gates.get(key) is True
        else '<li>✗ '+label+"</li>" for key, label in names
    )
    research = draft.get("business_research") or {}
    evidence = "".join(
        "<li><strong>"+esc(item.get("claim"))+"</strong><br><q>"+esc(item.get("quote"))+"</q></li>"
        for item in research.get("facts", []) if isinstance(item, dict)
    )
    steps_html = []
    for index, step in enumerate(draft.get("steps") or [], 1):
        sections = step.get("sections") or {}
        parts = "".join("<p>"+esc(sections.get(key))+"</p>" for key in
                        ("greeting", "business_intro", "research_intro",
                         "tailored_benefit", "invitation", "closing"))
        steps_html.append(
            '<div class="email"><h3>'+f"Email {index}: "+esc(step.get("subject"))+
            "</h3>"+parts+"</div>"
        )
    status = row.get("email_gate_status") or "blocked"
    status_label = ("Controller passed; queued automatically" if status == "passed"
                    else "Blocked; will not send")
    source = research.get("source_url")
    if not isinstance(source, str) or not source.lower().startswith(("https://", "http://")):
        source = ""
    source_html = ('<a href="'+esc(source)+'" target="_blank" rel="noreferrer">Research source</a>'
                   if source else "No website URL saved")
    return ('<article class="draft"><h2>'+esc(row.get("name"))+
            '</h2><div class="muted">'+esc(row.get("category"))+" · "+
            esc(row.get("email"))+" · <span class='status'>"+
            esc(status_label)+"</span></div><h3>Controller gate checklist</h3><ul>"+
            checklist+"</ul><h3>Saved business research</h3><p>"+source_html+
            "</p><ul>"+evidence+"</ul>"+ "".join(steps_html)+"</article>")



@bp.route("/api/prospects/preview-proposal", methods=["POST"])
def preview_proposal():
    """Run the production website research and Qwen gates without saving or sending."""
    data = request.get_json(force=True, silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Preview details must be sent as a JSON object."}), 400
    website = str(data.get("website") or "").strip()
    category = str(data.get("category") or "local business").strip()[:120]
    if len(website) > 2048 or not website.startswith(("https://", "http://")):
        return jsonify({"error": "Enter a website beginning with https:// or http://."}), 400

    try:
        parsed = urlsplit(website)
    except ValueError:
        return jsonify({"error": "Enter a valid public business website URL."}), 400
    if not parsed.hostname or parsed.username or parsed.password:
        return jsonify({"error": "Enter a public business website URL."}), 400
    try:
        if not ip_address(parsed.hostname).is_global:
            return jsonify({"error": "The test website must use a public address."}), 400
    except ValueError:
        pass

    requested_name = str(data.get("name") or "").strip()[:160]
    requested_recipient = str(data.get("recipient") or "").strip()[:254]
    try:
        harvested = harvest_site("qwen-proposal-preview", website)
        if not harvested.page_text:
            return jsonify({"error": "Could not read usable text from that website."}), 422
        # A URL is an address, not a business name. Prefer the page-declared
        # identity; use a neutral greeting if the site exposes no name.
        name = (requested_name or str(getattr(harvested, "business_name", "") or "").strip())[:160]
        # The supplied URL is the prospect's website. Search it (including
        # contact pages) for the prospect's public email unless the user gave
        # an explicit preview-only recipient override.
        recipient = requested_recipient or str(getattr(harvested, "email", "") or "").strip()
        recipient_source = (
            "provided" if requested_recipient
            else str(getattr(harvested, "source", "") or "") or None
        )
        recipient_source_url = None
        if recipient and recipient_source and recipient_source != "provided":
            recipient_source_url = (
                website if recipient_source == "homepage" else recipient_source
            )
        # Identical inputs reuse the controller checkpoint after a transient
        # local-model failure; changed site text or sender settings get a new ID.
        task_identity = json.dumps({
            "name": name, "category": category, "website": website,
            "site_text": harvested.page_text,
            "sender": llm_writer.OUTREACH_IDENTITY,
            "offer": llm_writer.OUTREACH_OFFER,
            "template": llm_writer.OUTREACH_TEMPLATE,
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        task_key = hashlib.sha256(task_identity.encode("utf-8")).hexdigest()[:32]
        lead = {"place_key": "qwen-proposal-preview-" + task_key, "name": name,
                "category": category, "fit_reason": "", "website": website,
                "website_text": harvested.page_text}
        research = llm_writer._make_research(lead, harvested.page_text)
        if research is None:
            return jsonify({"error": "The site text was captured, but the controller could not build a research packet. Check the configured service catalog."}), 422
        gate_failure = {}
        draft = llm_writer.compose_emails(
            lead, harvested.page_text, diagnostics=gate_failure)
        if not draft:
            section = str(gate_failure.get("section") or "unknown section")
            reason = str(gate_failure.get("reason") or "the writer did not return a valid draft")
            attempt = gate_failure.get("attempt")
            attempt_text = f" after {attempt} attempts" if attempt else ""
            if section == "contact details":
                message = f"Email template setup is incomplete: {reason}."
            elif section == "tailored_benefit":
                message = (f"Qwen could not complete the researched benefit paragraph{attempt_text}: "
                           f"{reason}.")
            else:
                message = f"Controller stopped at {section}{attempt_text}: {reason}."
            return jsonify({"error": message}), 422
        lead.update({"llm_emails": draft, "email_gate_status": "passed"})
        emails = []
        decoded = json.loads(draft)
        for index, step in enumerate(decoded["steps"]):
            rendered = templates.render_email("preview", index, lead)
            if rendered is None:
                return jsonify({"error": f"Email {index + 1} failed controller revalidation."}), 422
            subject, body, html_body = rendered
            logo = mailer._all_by_devoll_logo()
            if logo is not None and "cid:all-by-devoll-logo" in html_body:
                logo_data = base64.b64encode(logo.read_bytes()).decode("ascii")
                html_body = html_body.replace(
                    "cid:all-by-devoll-logo", f"data:image/png;base64,{logo_data}")
            catalog = llm_writer._service_catalog()
            selected = {item["service_id"]: catalog[item["service_id"]]
                        for item in research["service_matches"]}
            emails.append({
                "number": index + 1,
                "subject": subject,
                "body": body,
                "html": html_body,
                "service_ids": step.get("service_ids", []),
                "services": [selected[item] for item in step.get("service_ids", [])
                             if item in selected],
            })
        return jsonify({"ok": True, "sent": False, "saved": False,
                        "name": name, "website": website, "recipient": recipient or None,
                        "recipient_source": recipient_source,
                        "recipient_source_url": recipient_source_url,
                        "research": research["facts"],
                        "service_fits": research["service_matches"],
                        "gates": decoded["gate_checklist"], "emails": emails})
    except Exception as exc:
        return jsonify({"error": f"Preview failed ({type(exc).__name__}): {exc}"}), 502



_TEST_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _default_test_recipient() -> str:
    return str(
        os.environ.get("TEST_SEND_ADDRESS")
        or TEST_SEND_ADDRESS
        or os.environ.get("SMTP_EMAIL")
        or SMTP.get("email")
        or ""
    ).strip()


def _inline_logo_data_uri(html_body: str) -> str:
    logo = mailer._all_by_devoll_logo()
    if logo is not None and "cid:all-by-devoll-logo" in html_body:
        logo_data = base64.b64encode(logo.read_bytes()).decode("ascii")
        return html_body.replace(
            "cid:all-by-devoll-logo", f"data:image/png;base64,{logo_data}"
        )
    return html_body


def _verify_imap_inbox(
    email_addr: str,
    app_password: str,
    *,
    expect_subject: str = "",
) -> dict:
    """Verify IMAP inbox login and optionally confirm the test message arrived."""
    host = str(os.environ.get("IMAP_HOST") or IMAP.get("host") or "imap.gmail.com").strip()
    port = int(os.environ.get("IMAP_PORT") or IMAP.get("port") or 993)
    client = imaplib.IMAP4_SSL(host, port, timeout=15)
    try:
        client.login(email_addr, app_password.replace(" ", ""))
        status, count_data = client.select("INBOX", readonly=True)
        inbox_total = int(count_data[0]) if status == "OK" and count_data and count_data[0] else 0
        found = False
        if expect_subject and status == "OK":
            safe_subj = expect_subject.replace('"', "").strip()
            for attempt in range(4):
                if attempt > 0:
                    time.sleep(2)
                    client.select("INBOX", readonly=True)
                typ, data = client.search(None, f'(SUBJECT "{safe_subj}")')
                if typ == "OK" and data and data[0].strip():
                    found = True
                    break
        return {
            "ok": True,
            "host": host,
            "port": port,
            "inbox_messages": inbox_total,
            "delivered_visible_in_inbox": found,
        }
    except Exception as exc:
        return {
            "ok": False,
            "host": host,
            "port": port,
            "inbox_messages": 0,
            "delivered_visible_in_inbox": False,
            "error": str(exc),
        }
    finally:
        try:
            client.logout()
        except Exception:
            pass


@bp.route("/api/prospects/test-send-pipeline", methods=["POST"])
def test_send_pipeline():
    """Send ONE live test email to a chosen inbox and verify IMAP receiving.

    Never saves a prospect, never modifies campaign queues, and never emails
    anyone other than the single recipient address entered in this test form.
    """
    data = request.get_json(force=True, silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Test request must be a JSON object."}), 400

    mode = str(data.get("mode") or "full").strip().lower()
    if mode not in ("full", "quick"):
        return jsonify({"ok": False, "error": "Test mode must be full or quick."}), 400

    recipient = str(data.get("recipient") or _default_test_recipient()).strip()[:254]
    if not _TEST_EMAIL_RE.fullmatch(recipient):
        return jsonify({"ok": False, "error": "Enter a valid test recipient email address (e.g. you@gmail.com)."}), 400

    smtp_email, smtp_pass = mailer._credentials()
    if not smtp_email or not smtp_pass:
        return jsonify({
            "ok": False,
            "error": "Your Gmail address and App Password are not configured yet. Save them in El Grande Settings first.",
        }), 400

    check_imap = bool(data.get("check_imap", True))
    checks = [{
        "name": "Gmail sender credentials",
        "ok": True,
        "detail": f"Configured sender account: {smtp_email}",
    }]
    preview_meta = None

    if mode == "full":
        website = str(data.get("website") or "").strip()
        category = str(data.get("category") or "local business").strip()[:120]
        requested_name = str(data.get("name") or "").strip()[:160]
        if len(website) > 2048 or not website.startswith(("https://", "http://")):
            return jsonify({"ok": False, "error": "Enter a business website beginning with https:// or http:// (or use Quick SMTP & IMAP test)."}), 400
        try:
            parsed = urlsplit(website)
        except ValueError:
            return jsonify({"ok": False, "error": "Enter a valid public business website URL."}), 400
        if not parsed.hostname or parsed.username or parsed.password:
            return jsonify({"ok": False, "error": "Enter a public business website URL."}), 400
        try:
            if not ip_address(parsed.hostname).is_global:
                return jsonify({"ok": False, "error": "The test website must use a public address."}), 400
        except ValueError:
            pass

        try:
            harvested = harvest_site("qwen-live-send-test", website)
            if not harvested.page_text:
                return jsonify({"ok": False, "error": "Could not read usable text from that website."}), 422
            name = (requested_name or str(getattr(harvested, "business_name", "") or "").strip())[:160]
            task_identity = json.dumps({
                "name": name, "category": category, "website": website,
                "site_text": harvested.page_text,
                "sender": llm_writer.OUTREACH_IDENTITY,
                "offer": llm_writer.OUTREACH_OFFER,
                "template": llm_writer.OUTREACH_TEMPLATE,
            }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            task_key = hashlib.sha256(task_identity.encode("utf-8")).hexdigest()[:32]
            lead = {
                "place_key": "qwen-proposal-preview-" + task_key,
                "name": name,
                "category": category,
                "fit_reason": "",
                "website": website,
                "website_text": harvested.page_text,
            }
            research = llm_writer._make_research(lead, harvested.page_text)
            if research is None:
                return jsonify({"ok": False, "error": "Could not build a controller research packet from that website."}), 422
            gate_failure = {}
            draft = llm_writer.compose_emails(lead, harvested.page_text, diagnostics=gate_failure)
            if not draft:
                reason = str(gate_failure.get("reason") or "the writer did not return a valid draft")
                return jsonify({"ok": False, "error": f"Qwen could not finish the test draft: {reason}."}), 422
            lead.update({"llm_emails": draft, "email_gate_status": "passed"})
            rendered = templates.render_email("preview", 0, lead)
            if rendered is None:
                return jsonify({"ok": False, "error": "Email 1 failed controller revalidation."}), 422
            raw_subject, plain_body, raw_html = rendered
            decoded = json.loads(draft)
            test_subject = f"[El Grande Test] {raw_subject}"
            checks.append({
                "name": "Website scan & Qwen draft",
                "ok": True,
                "detail": f"Passed all controller gates for {name or website}",
            })
            preview_meta = {
                "name": name,
                "website": website,
                "research": research["facts"],
                "service_fits": research["service_matches"],
                "gates": decoded.get("gate_checklist") or {},
            }
        except Exception as exc:
            return jsonify({"ok": False, "error": f"Drafting test failed ({type(exc).__name__}): {exc}"}), 502
    else:
        biz = _business_label()
        sender = str(llm_writer.OUTREACH_IDENTITY.get("from_name") or "").strip() or biz
        tag = int(time.time()) % 10000
        test_subject = f"[El Grande Test] Live email send & receive check #{tag}"
        greeting = f"Hi from {biz},"
        body_main = (
            f"This is a live end-to-end email send and receive test triggered from El Grande on your computer by {sender}.\n\n"
            f"If you are reading this message in {recipient}, your outbound Gmail SMTP sending is working properly. "
            "No prospects were contacted and nothing was added to any outreach queue."
        )
        footer = templates._footer_note()
        plain_body = f"{greeting}\n\n{body_main}\n\n--\n{footer}"
        raw_html = templates._render_html(greeting, body_main, footer)
        checks.append({
            "name": "Website scan & Qwen draft",
            "ok": True,
            "detail": "Skipped (Quick SMTP & IMAP test mode)",
        })

    smtp_host = str(os.environ.get("SMTP_HOST") or SMTP.get("host") or "smtp.gmail.com").strip()
    smtp_port = int(os.environ.get("SMTP_PORT") or SMTP.get("port") or 587)
    send_res = mailer.send_email(
        recipient,
        test_subject,
        plain_body,
        dry_run=False,
        html_body=raw_html,
        attempts=2,
    )
    if send_res.status != "sent":
        checks.append({
            "name": "SMTP live send",
            "ok": False,
            "detail": send_res.error or f"SMTP returned {send_res.status}",
        })
        return jsonify({
            "ok": False,
            "sent": False,
            "saved": False,
            "error": send_res.error or "SMTP test send failed.",
            "checks": checks,
        }), 502

    checks.append({
        "name": "SMTP live send",
        "ok": True,
        "detail": f"Delivered via {smtp_host}:{smtp_port} from {smtp_email} to {recipient}",
    })

    imap_result = None
    if check_imap:
        same_mailbox = recipient.lower() == smtp_email.lower()
        imap_result = _verify_imap_inbox(
            smtp_email,
            smtp_pass,
            expect_subject=test_subject if same_mailbox else "",
        )
        if imap_result["ok"]:
            checks.append({
                "name": "IMAP inbox login",
                "ok": True,
                "detail": f"Connected to {imap_result['host']}:{imap_result['port']} ({imap_result['inbox_messages']} messages in INBOX)",
            })
            if same_mailbox:
                checks.append({
                    "name": "Inbox arrival confirmation",
                    "ok": bool(imap_result["delivered_visible_in_inbox"]),
                    "detail": (
                        "Confirmed: test email landed in INBOX!"
                        if imap_result["delivered_visible_in_inbox"]
                        else "Sent via SMTP; Gmail may take a few extra seconds to index it in INBOX (check your inbox)."
                    ),
                })
            else:
                checks.append({
                    "name": "Inbox arrival confirmation",
                    "ok": True,
                    "detail": f"Sent to {recipient} (separate from sender {smtp_email}); open {recipient} to view it.",
                })
        else:
            checks.append({
                "name": "IMAP inbox login",
                "ok": False,
                "detail": f"IMAP check failed ({imap_result.get('error', 'unknown error')})",
            })

    return jsonify({
        "ok": True,
        "mode": mode,
        "sent": True,
        "saved": False,
        "from_email": smtp_email,
        "to_email": recipient,
        "subject": test_subject,
        "body": plain_body,
        "html": _inline_logo_data_uri(raw_html),
        "checks": checks,
        "imap": imap_result,
        "preview": preview_meta,
    })


@bp.route("/api/prospects/import-csv", methods=["POST"])
def import_prospects_csv_route():
    """Import prospects from an uploaded CSV file or JSON csv_text payload."""
    csv_text = ""
    source_label = "CSV import"
    if request.files.get("file"):
        uploaded = request.files["file"]
        raw = uploaded.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            return jsonify({"error": "CSV file must be 2 MB or smaller."}), 400
        csv_text = raw.decode("utf-8-sig", errors="replace")
        if uploaded.filename:
            source_label = f"CSV: {uploaded.filename[:80]}"
    else:
        data = request.get_json(silent=True) or {}
        csv_text = str(data.get("csv_text") or "")
        if len(csv_text.encode("utf-8")) > 2 * 1024 * 1024:
            return jsonify({"error": "CSV text must be 2 MB or smaller."}), 400
        if str(data.get("source") or "").strip():
            source_label = str(data["source"]).strip()[:80]
    if not csv_text.strip():
        return jsonify({"error": "Choose a CSV file or paste CSV rows with a header line first."}), 400
    try:
        with store.connect() as conn:
            result = store.import_prospects_csv(conn, csv_text, source_label=source_label)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify({"ok": True, **result})


@bp.route("/prospects")
def prospects_page():
    with store.connect() as conn:
        rows = store.initial_contacts(conn)
        summary = store.prospect_pipeline_summary(conn)
        recent_runs = store.recent_discovery_runs(conn, limit=10)
    email_count = sum(bool(row["email"]) for row in rows)
    phone_count = sum(bool(row["phone"]) for row in rows)
    body = "".join(_row(row) for row in rows)
    return Response(_page(body, len(rows), email_count, phone_count,
                          summary=summary, recent_runs=recent_runs),
                    mimetype="text/html")


def _row(contact):
    esc = lambda value: html.escape(str(value or ""), quote=True)
    email = (f'<a href="mailto:{esc(contact["email"])}">{esc(contact["email"])}</a>'
             if contact["email"] else "—")
    phone = (f'<a href="tel:{esc(contact["phone"])}">{esc(contact["phone"])}</a> '
             f'<a href="/dialer?lead={esc(contact["place_key"])}" style="font-size:12px">[Dial]</a>'
             if contact["phone"] else "—")
    source_url = contact.get("discovery_url") or ""
    source = (f'<a href="{esc(source_url)}" target="_blank" rel="noreferrer">'
              f'{esc(contact.get("discovery_source") or "Initial list")}</a>'
              if source_url else esc(contact.get("discovery_source") or "Initial list"))
    website = (f'<a href="{esc(contact["website"])}" target="_blank" rel="noreferrer">'
               f'{esc(contact["website"])}</a>' if contact.get("website") else "—")
    location = ("County match" if contact.get("location_verified") else
                ("Check location" if contact.get("discovery_source") else "—"))
    return ("<tr><td><strong>"+esc(contact["name"])+"</strong></td><td>"+
            esc(contact["address"])+"</td><td>"+source+"</td><td>"+website+
            "</td><td>"+email+"</td><td>"+phone+
            "</td><td>"+esc(contact["fit_reason"])+"</td><td>"+
            esc(contact["email_status"] or "Not checked")+"</td><td>"+
            location+"</td></tr>")


def _discovery_log_html(summary, recent_runs):
    esc = lambda value: html.escape(str(value or ""), quote=True)
    summary = summary or {}
    recent_runs = recent_runs or []
    last_at = summary.get("last_discovery_at") or "Not run yet"
    last_src = summary.get("last_discovery_source") or "—"
    rows_html = ""
    for run in recent_runs:
        rows_html += (
            "<tr><td>" + esc(run.get("ended_at")) + "</td>"
            "<td>" + esc(run.get("source")) + "</td>"
            "<td>" + esc(run.get("query")) + "</td>"
            "<td>" + str(int(run.get("new_count") or 0)) + " new / "
            + str(int(run.get("merged_count") or 0)) + " dupes</td>"
            "<td>" + str(int(run.get("with_website_count") or 0)) + "</td>"
            "<td>" + esc(run.get("outcome")) + "</td></tr>"
        )
    table = (
        '<table><thead><tr><th>Finished</th><th>Source</th><th>Search</th>'
        '<th>Compiled</th><th>Websites</th><th>Outcome</th></tr></thead><tbody>'
        + rows_html + '</tbody></table>'
        if rows_html else '<p class="hint">No automatic discovery runs logged yet.</p>'
    )
    return (
        '<section id="discovery-log"><strong>Compiled list &amp; discovery running log</strong>'
        '<p class="hint">Autopilot compiles Manistee Chamber + Google listings once a day '
        '(or whenever the waiting list runs out), logs company websites, deduplicates against '
        'already-logged businesses, and then scans each website for public emails in small batches. '
        'Last discovery scan: <strong>' + esc(last_at) + '</strong> (' + esc(last_src) + ').</p>'
        '<details><summary style="cursor:pointer;color:#b9eee5">Recent discovery log ('
        + str(len(recent_runs)) + ' runs)</summary>' + table + '</details></section>'
    )


def _page(rows, total, emails, phones, summary=None, recent_runs=None):
    default_test_to = html.escape(_default_test_recipient(), quote=True)
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Prospects | El Grande</title><style>
body{margin:0;background:#101512;color:#edf5f0;font:15px/1.5 system-ui,sans-serif}
header,main{max-width:1500px;margin:auto;padding:20px}
header{background:#164c48}h1{margin:0 0 5px}a{color:#71ddd0}
.cards{display:flex;gap:12px;margin:18px 0}.card,section{background:#1a2521;
border:1px solid #33463f;border-radius:12px;padding:16px}.card{min-width:130px}
.card strong{display:block;font-size:24px}.actions{display:flex;gap:12px;margin:16px 0}
button{background:#0c9d91;color:white;border:0;border-radius:8px;padding:12px 16px;
font-weight:700;cursor:pointer}button:disabled{opacity:.6}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:11px;
border-bottom:1px solid #34453e;vertical-align:top}th{position:sticky;top:0;background:#23322c}
.table{overflow:auto;max-height:68vh}.hint{color:#bed0c7;font-size:13px}
.preview-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
.preview-grid label{display:grid;gap:5px;font-size:13px}.preview-grid input{box-sizing:border-box;
width:100%;padding:10px;border:1px solid #53665d;border-radius:7px;background:#111a16;color:#fff}
.preview-email{background:#111a16;border:1px solid #33463f;border-radius:10px;padding:16px;margin:14px 0}
.preview-email pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#fff;color:#111;padding:16px;border-radius:8px}
.preview-email iframe{width:100%;height:600px;border:1px solid #d1d5db;border-radius:8px;background:#fff}
.preview-services{color:#b9eee5}.preview-result{margin-top:18px}
textarea.csv-box{box-sizing:border-box;width:100%;min-height:90px;padding:10px;border:1px solid #53665d;border-radius:7px;background:#111a16;color:#fff;font:13px/1.4 monospace}
""" + _NAV_CSS + """
</style>""" + _nav_bar("prospects") + """<header><h1>""" + html.escape(_prospects_heading()) + """</h1>
<div>Imported CSV lists, saved contacts, and local discoveries · stored in local SQLite</div></header>
<main><div class="cards"><div class="card"><strong>"""+str(total)+"""</strong>prospects</div>
<div class="card"><strong>"""+str((summary or {}).get("with_website", 0))+"""</strong>websites logged</div>
<div class="card"><strong>"""+str(emails)+"""</strong>public emails</div>
<div class="card"><strong>"""+str((summary or {}).get("pending_scan", 0))+"""</strong>waiting to scan</div>
<div class="card"><strong>"""+str((summary or {}).get("drafted", 0))+"""</strong>drafted / ready</div>
<div class="card"><strong>"""+str(phones)+"""</strong>public phone numbers</div></div>""" + _discovery_log_html(summary, recent_runs) + """
<section id="proposal-preview"><strong>Test Qwen email writing, live sending &amp; inbox receiving</strong>
<p class="hint">Enter your own website or another business website. El Grande reads the public site, runs the same controller and local Qwen stages used for outreach, then displays all three finished emails, selected services, research evidence, and gate results. Use <strong>Generate all three email previews</strong> for a no-send dry run, or use <strong>Live send &amp; receive check</strong> below to fire one real test email through your connected Gmail and verify inbox receiving. Neither test creates a prospect or adds anything to a campaign queue.
<a href="http://127.0.0.1:8765/settings/templates">Manage saved email templates</a></p>
<div class="preview-grid">
<label>Business website<input id="preview-website" type="url" placeholder="https://example.com" required></label>
<label>Business name<input id="preview-name" type="text" placeholder="Uses the business name published on the website"></label>
<label>Business type or category<input id="preview-category" type="text" placeholder="Jewelry store, welder, construction company"></label>
<label>Recipient email (display only for preview)<input id="preview-recipient" type="email" placeholder="Optional; never sent in preview"></label>
</div>
<p><button id="preview-button" onclick="previewProposal()">Generate all three email previews (no send)</button></p>
<hr style="border:0;border-top:1px solid rgba(255,255,255,.35);margin:16px 0">
<strong>Live send &amp; receive check (uses your connected Gmail)</strong>
<p class="hint">Sends ONE real test email to the single address below via your configured SMTP account and checks your IMAP inbox connection so you can verify sending and receiving end-to-end.</p>
<div class="preview-grid">
<label>Send live test email to<input id="live-test-recipient" type="email" value=""+default_test_to+"" placeholder="tomeygeneralcompanyllc@gmail.com"></label>
</div>
<div class="actions">
<button id="live-send-full-btn" onclick="testLiveSend('full')">Draft with Qwen &amp; send 1 live test email + verify inbox</button>
<button id="live-send-quick-btn" onclick="testLiveSend('quick')">Quick SMTP &amp; IMAP check (no Qwen wait)</button>
</div>
<p id="preview-status" class="hint" aria-live="polite"></p><div id="preview-result" class="preview-result"></div></section>
<section id="csv-import"><strong>Import your own prospects (CSV)</strong>
<p class="hint">Upload a CSV file or paste rows with a header row (supported columns: <code>name, website, email, phone, category, address, notes</code>). Works for any city or trade.</p>
<div class="actions"><input id="csv-file" type="file" accept=".csv,text/csv"></div>
<textarea id="csv-text" class="csv-box" placeholder="name,website,email,phone,category,address&#10;Oak Street Bistro,https://oakstreetbistro.com,info@oakstreetbistro.com,(555) 234-5678,Restaurant,Grand Rapids MI"></textarea>
<div class="actions"><button id="import-csv-btn" onclick="importCsv()">Import CSV prospects</button>
<button id="prepare" onclick="prepareContacts()">Check and draft saved emails</button></div>
<p id="csv-status" class="hint" aria-live="polite"></p>
<details style="margin-top:12px"><summary style="cursor:pointer;color:#b9eee5">Optional: Scan Manistee Area Chamber directory</summary>
<p class="hint">Scan the public Manistee Area Chamber member directory in resumable batches of 100 and look up published emails on member websites.</p>
<div class="actions"><button id="discover" onclick="discoverBusinesses()">Scan next Chamber batch and find emails</button></div>
</details>
<strong>Email workflow</strong><p class="hint">Save your SMTP/IMAP account and sender identity in
<a href="http://127.0.0.1:8765/settings#outreach-email">El Grande Settings</a>. Then prepare the listed emails:
the app checks syntax and mail-domain DNS, qualifies the record, and assesses website facts and service fit
deterministically before asking local Qwen to write a three-step sequence from that bounded packet.
Every paragraph must pass its controller gate before the sequence is eligible for automatic sending.
No per-message approval is required; the campaign timer respects the daily cap, reply pause and opt-out suppression.</p>
<div class="actions">
<a href="/outreach">Open email campaigns</a><a href="/email-drafts">View Qwen controller gate results</a><a href="/terminal">View run progress</a>
<a href="/">Open prospecting</a></div>
<p id="status" class="hint" aria-live="polite"></p></section>
<div class="table"><table><thead><tr><th>Business</th><th>Area</th><th>Source</th><th>Website</th><th>Public email</th>
<th>Public phone</th><th>Service focus</th><th>Email check</th><th>Location</th></tr></thead>
<tbody>"""+rows+"""</tbody></table></div></main>
<script>async function startJob(id,url,message){const b=document.getElementById(id);
const s=document.getElementById('status');b.disabled=true;s.textContent=message;
try{const r=await fetch(url,{method:'POST'});const d=await r.json();
if(!r.ok)throw new Error(d.error||'Could not start the job.');
s.textContent='Started. Follow live progress on the Outreach terminal.';
}catch(e){s.textContent=e.message;b.disabled=false}}
async function importCsv(){const btn=document.getElementById('import-csv-btn');const st=document.getElementById('csv-status');const fileInput=document.getElementById('csv-file');const text=document.getElementById('csv-text').value.trim();btn.disabled=true;st.textContent='Importing CSV…';try{let resp;if(fileInput&&fileInput.files&&fileInput.files.length){const fd=new FormData();fd.append('file',fileInput.files[0]);resp=await fetch('/api/prospects/import-csv',{method:'POST',body:fd});}else{resp=await fetch('/api/prospects/import-csv',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({csv_text:text})});}const d=await resp.json();if(!resp.ok)throw new Error(d.error||'CSV import failed.');st.textContent='Imported '+d.inserted+' new, updated '+d.updated+', skipped '+d.skipped+'. Reloading…';setTimeout(()=>window.location.reload(),600);}catch(e){st.textContent=e.message;btn.disabled=false}}
function prepareContacts(){return startJob('prepare','/api/prospects/prepare',
'Checking saved emails and preparing local Qwen drafts…')}
function discoverBusinesses(){return startJob('discover','/api/prospects/discover',
'Scanning Chamber listings, business websites and public emails…')}
function node(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
function previewProposal(){const button=document.getElementById('preview-button');
const status=document.getElementById('preview-status');const resultBox=document.getElementById('preview-result');
const payload={website:document.getElementById('preview-website').value.trim(),
name:document.getElementById('preview-name').value.trim(),
category:document.getElementById('preview-category').value.trim(),
recipient:document.getElementById('preview-recipient').value.trim()};
if(!payload.website){status.textContent='Enter a business website first.';return}
button.disabled=true;resultBox.replaceChildren();status.textContent='Reading the website and writing the controller-gated sequence with local Qwen…';
fetch('/api/prospects/preview-proposal',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify(payload)}).then(async response=>{const data=await response.json();
if(!response.ok)throw new Error(data.error||'The preview failed.');
status.textContent='Preview complete. Nothing was sent, saved as a prospect, or queued.';
resultBox.append(node('h2',data.name+' — controller research'));
resultBox.append(node('p',data.website));
if(data.recipient)resultBox.append(node('p','Displayed recipient only: '+data.recipient));
const facts=node('ul');for(const fact of data.research||[])facts.append(node('li',fact.quote));
resultBox.append(node('h3','Website evidence'),facts);
const fits=node('ul');for(const fit of data.service_fits||[]){const li=node('li');
li.append(node('strong',fit.service_id.replaceAll('_',' ')+': '));li.append(document.createTextNode(fit.reason));fits.append(li)}
resultBox.append(node('h3','Controller-assessed service fits'),fits);
const gates=node('ul');for(const [key,passed] of Object.entries(data.gates||{}))
gates.append(node('li',(passed?'PASS  ':'FAIL  ')+key.replaceAll('_',' '),passed?'preview-services':''));
resultBox.append(node('h3','Gate checklist'),gates);
for(const email of data.emails||[]){const card=node('article',undefined,'preview-email');
card.append(node('h2','Email '+email.number));card.append(node('p','Subject: '+email.subject));
if(data.recipient)card.append(node('p','To: '+data.recipient));
card.append(node('p','Controller-selected services: '+(email.services||[]).join(', '),'preview-services'));
card.append(node('h3','Plain-text email as sent'));card.append(node('pre',email.body));
card.append(node('h3','HTML email preview, including logo'));
const frame=node('iframe');frame.setAttribute('sandbox','');frame.title='Email '+email.number+' HTML preview';
frame.srcdoc=email.html;card.append(frame);resultBox.append(card)}})
.catch(error=>{status.textContent=error.message||'Could not reach the local outreach service.';})
.finally(()=>{button.disabled=false})}
function testLiveSend(mode){
  const fullBtn=document.getElementById('live-send-full-btn');
  const quickBtn=document.getElementById('live-send-quick-btn');
  const status=document.getElementById('preview-status');
  const resultBox=document.getElementById('preview-result');
  const to=document.getElementById('live-test-recipient').value.trim();
  const website=document.getElementById('preview-website').value.trim();
  if(!to){status.textContent='Enter a test recipient email address first.';return}
  if(mode==='full'&&!website){status.textContent='Enter a business website above to test full Qwen drafting + live send (or click Quick SMTP & IMAP check).';return}
  fullBtn.disabled=true;quickBtn.disabled=true;resultBox.replaceChildren();
  status.textContent=(mode==='full'
    ?'Scanning website, drafting Email 1 with local Qwen, sending 1 live test email, and checking your IMAP inbox…'
    :'Sending 1 quick live test email via Gmail SMTP and verifying IMAP inbox login…');
  fetch('/api/prospects/test-send-pipeline',{
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({
      mode:mode,
      recipient:to,
      website:website,
      name:document.getElementById('preview-name').value.trim(),
      category:document.getElementById('preview-category').value.trim(),
      check_imap:true
    })
  }).then(async response=>{
    const data=await response.json();
    if(data.checks&&data.checks.length){
      resultBox.append(node('h2','Live email send & receive checklist'));
      const list=node('ul');
      for(const item of data.checks){
        list.append(node('li',(item.ok?'PASS  ':'FAIL  ')+item.name+' — '+item.detail,item.ok?'preview-services':''));
      }
      resultBox.append(list);
    }
    if(!response.ok)throw new Error(data.error||'Live email test failed.');
    status.textContent='Live test email sent to '+data.to_email+'! Check your inbox to confirm receipt.';
    const card=node('article',undefined,'preview-email');
    card.append(node('h2','Delivered test email'));
    card.append(node('p','From: '+data.from_email+'  →  To: '+data.to_email));
    card.append(node('p','Subject: '+data.subject));
    card.append(node('h3','Plain-text email sent'));
    card.append(node('pre',data.body));
    if(data.html){
      card.append(node('h3','HTML email sent'));
      const frame=node('iframe');frame.setAttribute('sandbox','');frame.title='Sent test email HTML';
      frame.srcdoc=data.html;card.append(frame);
    }
    resultBox.append(card);
  }).catch(error=>{
    status.textContent=error.message||'Could not complete live email test.';
  }).finally(()=>{fullBtn.disabled=false;quickBtn.disabled=false;});
}
</script></html>"""
