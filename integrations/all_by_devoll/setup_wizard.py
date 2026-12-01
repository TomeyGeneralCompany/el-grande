"""First-run onboarding wizard for business identity, email, and Qwen outreach templates."""
import html

import mavis_theme
import office_settings

STARTER_TEMPLATE = {
    "OUTREACH_TEMPLATE_GREETING": "Hello {business_name} team,",
    "OUTREACH_TEMPLATE_INTRO": (
        "This is {sender}, {title}, with {business_name}. We provide {services}."
    ),
    "OUTREACH_TEMPLATE_RESEARCH_INTRO": (
        "After reviewing your website, we believe your business may benefit "
        "from the following options:"
    ),
    "OUTREACH_TEMPLATE_INVITATION": (
        "If you would like more information or a quote, contact us at {email}, call {phone}, or visit {website}."
    ),
    "OUTREACH_TEMPLATE_CLOSING": "Thank you very much for your time and consideration.",
    "OUTREACH_TEMPLATE_SUBJECTS": "a local service question | following up | closing the loop",
    "OUTREACH_REPLY_NOTE": (
        "Not a fit? Just reply UNSUBSCRIBE and we will remove your address immediately."
    ),
}


def _input(settings, key, label, kind="text", hint="", placeholder="", secret=False, required=False):
    defaults = {
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_PORT": "587",
        "IMAP_HOST": "imap.gmail.com",
        "IMAP_PORT": "993",
    }
    raw = settings.get(key, defaults.get(key, ""))
    shown = "" if secret else html.escape(str(raw), quote=True)
    ph = ("Saved — leave blank to keep" if secret and raw else placeholder)
    req = " required" if required else ""
    extra = f"<small>{html.escape(hint)}</small>" if hint else ""
    return (
        f"<label>{html.escape(label)}"
        f"<input name=\"{key}\" type=\"{kind}\" value=\"{shown}\" "
        f"placeholder=\"{html.escape(ph, quote=True)}\" autocomplete=\"off\"{req}>"
        f"{extra}</label>"
    )


def _textarea(settings, key, label, hint="", placeholder="", rows=3):
    raw = settings.get(key, "")
    shown = html.escape(str(raw))
    extra = f"<small>{html.escape(hint)}</small>" if hint else ""
    return (
        f"<label>{html.escape(label)}"
        f"<textarea name=\"{key}\" rows=\"{rows}\" "
        f"placeholder=\"{html.escape(placeholder, quote=True)}\">{shown}</textarea>"
        f"{extra}</label>"
    )


def save_setup(data):
    """Validate and persist first-run onboarding settings and mark setup complete."""
    payload = dict(data)
    smtp_email = str(payload.get("SMTP_EMAIL", "")).strip()
    smtp_password = str(payload.get("SMTP_APP_PASSWORD", "")).strip()
    if smtp_email:
        if not str(payload.get("ABD_IMAP_USER", "")).strip():
            payload["ABD_IMAP_USER"] = smtp_email
        if not str(payload.get("OUTREACH_CONTACT_EMAIL", "")).strip():
            payload["OUTREACH_CONTACT_EMAIL"] = smtp_email
        if not str(payload.get("ABD_OWNER_REPORT_TO", "")).strip():
            payload["ABD_OWNER_REPORT_TO"] = smtp_email
    if smtp_password and not str(payload.get("ABD_IMAP_APP_PASSWORD", "")).strip():
        payload["ABD_IMAP_APP_PASSWORD"] = smtp_password
    payload["EL_GRANDE_SETUP_COMPLETE"] = "1"
    return office_settings.save(payload)


def page(settings, error="", notice=""):
    """Render the first-run onboarding and model-template setup page."""
    is_first_run = office_settings.needs_setup(settings)
    heading = "Welcome to El Grande — First-Run Setup" if is_first_run else "Business & Model Template Setup"
    subtitle = (
        "Configure your business identity, email account, services, and the outreach "
        "template Qwen uses to draft proposals. You can update any of these later in Settings."
    )
    merged = {**STARTER_TEMPLATE, **{k: v for k, v in settings.items() if str(v).strip()}}
    banner = ""
    if error:
        banner = f"<p class=\"notice\" style=\"border-color:#c0392b;color:#922b21\">{html.escape(error)}</p>"
    elif notice:
        banner = f"<p class=\"notice\">{html.escape(notice)}</p>"
    back_link = "" if is_first_run else "<p><a href=\"/\">Back to dashboard</a> · <a href=\"/settings\">All settings</a></p>"

    html_doc = (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{html.escape(heading)}</title>"
        "<style>"
        "body{font:16px/1.5 system-ui,sans-serif;margin:0;background:#f4f7f6;color:#142423}"
        "main{max-width:780px;margin:28px auto;padding:0 18px 40px}"
        "section{background:#fff;border:1px solid #d5e0de;border-radius:10px;padding:18px 20px;margin:16px 0}"
        "h1{margin:0 0 8px}h2{margin:0 0 8px;font-size:1.15rem}"
        "label{display:block;margin:10px 0;font-weight:600}"
        "input,textarea,select{width:100%;box-sizing:border-box;padding:9px 10px;margin-top:4px;"
        "border:1px solid #b9cac7;border-radius:6px;font:inherit;font-weight:400}"
        "small{display:block;font-weight:400;color:#4f6462;margin-top:3px}"
        ".fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}"
        ".actions{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-top:16px}"
        ".secondary{background:transparent;color:#142423;border:1px solid #8ea7a3}"
        ".muted{color:#4f6462;margin-top:0}"
        ".notice{padding:10px 14px;border:1px solid #2b7a78;border-radius:8px;background:#eef8f7}"
        "</style><style>" + mavis_theme.CSS + "</style></head><body><main>"
        + back_link +
        f"<h1>{html.escape(heading)}</h1>"
        f"<p class=\"muted\">{html.escape(subtitle)}</p>"
        + banner +
        "<form method=\"post\" action=\"/setup/save\">"
        "<section><h2>1. Your business &amp; sender identity</h2>"
        "<p class=\"muted\">Used in email signatures, contact lines, and your local desk.</p>"
        + _input(settings, "OUTREACH_BUSINESS_NAME", "Business name", placeholder="Acme Services LLC", required=True)
        + "<div class=\"fields\">"
        + _input(settings, "OUTREACH_FROM_NAME", "Your name", placeholder="Alex Rivera", required=True)
        + _input(settings, "OUTREACH_TITLE", "Your title", placeholder="Owner")
        + "</div><div class=\"fields\">"
        + _input(settings, "OUTREACH_WEBSITE", "Business website", placeholder="acmeservices.com", required=True)
        + _input(settings, "OUTREACH_PHONE", "Business phone (optional)", "tel", placeholder="(555) 234-5678")
        + "</div><div class=\"fields\">"
        + _input(settings, "OUTREACH_CONTACT_EMAIL", "Public business email", "email",
                 hint="Defaults to your sending email if left blank.", placeholder="hello@acmeservices.com")
        + _input(settings, "ABD_OWNER_REPORT_TO", "Owner summary email", "email",
                 hint="Where completed-job reports go; defaults to your sending email.", placeholder="owner@acmeservices.com")
        + "</div></section>"
        "<section><h2>2. Email account</h2>"
        "<p class=\"muted\">Connect the mailbox used for incoming desk requests and outgoing outreach.</p>"
        "<div class=\"fields\">"
        + _input(settings, "SMTP_EMAIL", "Sending email address", "email", placeholder="hello@acmeservices.com", required=True)
        + _input(settings, "SMTP_APP_PASSWORD", "Email app password", "password",
                 hint="Use an app password (not your regular login password). Leave blank to keep a saved password.",
                 secret=True)
        + "</div><div class=\"fields\">"
        + _input(settings, "SMTP_HOST", "SMTP server")
        + _input(settings, "SMTP_PORT", "SMTP port", "number")
        + _input(settings, "IMAP_HOST", "IMAP server")
        + _input(settings, "IMAP_PORT", "IMAP port", "number")
        + "</div>"
        + _input(settings, "TEST_SEND_ADDRESS", "Test email address (optional)", "email",
                 hint="Test drafts can only be sent to this address.", placeholder="you@acmeservices.com")
        + "</section>"
        "<section><h2>3. Services &amp; model writing brief</h2>"
        "<p class=\"muted\">Tell the local Qwen model what you offer and how to write the personalized benefit paragraph.</p>"
        + _textarea(settings, "OUTREACH_SERVICES", "Services you offer (semicolon-separated)",
                    hint="List each service separated by semicolons, e.g. commercial plumbing; emergency leak repair; drain maintenance. You can also write id: description.",
                    placeholder="commercial plumbing; emergency leak repair; preventive maintenance", rows=2)
        + _textarea(settings, "OUTREACH_WHAT_YOU_SELL", "Business &amp; offer summary",
                    hint="Two concrete sentences describing your business and services.",
                    placeholder="Acme Services is a commercial plumbing contractor serving Metro County. We handle emergency repairs and preventive maintenance.", rows=3)
        + _textarea(settings, "OUTREACH_ANGLE", "Value angle for prospects",
                    hint="Why a prospect might consider you (avoid invented prices or guarantees).",
                    placeholder="Offer a reliable, responsive local option for routine maintenance without claiming fixed savings.", rows=2)
        + _textarea(settings, "OUTREACH_MODEL_INSTRUCTIONS", "Extra instructions for Qwen (optional)",
                    hint="Tone, style, or constraints for the personalized paragraph Qwen generates.",
                    placeholder="Keep it practical, polite, and concise. Focus on minimizing downtime.", rows=2)
        + "</section>"
        "<section><h2>4. Email template for the model</h2>"
        "<p class=\"muted\">The controller fills these sections verbatim and asks Qwen to write only the personalized benefit paragraph between the research transition and contact invitation. Avoid quotes, backslashes, and percent signs.</p>"
        + _input(merged, "OUTREACH_TEMPLATE_GREETING", "Greeting line",
                 hint="Available placeholders: {business_name} or {prospect_name}")
        + _textarea(merged, "OUTREACH_TEMPLATE_INTRO", "Business introduction paragraph",
                    hint="Available placeholders: {sender}, {title}, {business_name}, {services}", rows=2)
        + _textarea(merged, "OUTREACH_TEMPLATE_RESEARCH_INTRO", "Transition before Qwen paragraph",
                    hint="Introduces the personalized paragraph Qwen writes from the prospect website.", rows=2)
        + _textarea(merged, "OUTREACH_TEMPLATE_INVITATION", "Contact / call-to-action paragraph",
                    hint="Available placeholders: {email}, {phone}, {website} ({phone} is omitted automatically if blank)", rows=2)
        + _input(merged, "OUTREACH_TEMPLATE_CLOSING", "Closing line")
        + _input(merged, "OUTREACH_TEMPLATE_SUBJECTS", "3-step subject lines (separated by |)",
                 hint="Initial email | first follow-up | final follow-up")
        + _input(merged, "OUTREACH_REPLY_NOTE", "Opt-out footer note")
        + "</section>"
        "<div class=\"actions\">"
        "<button type=\"submit\">Save setup &amp; open dashboard</button>"
        "</div></form>"
        "<form method=\"post\" action=\"/setup/skip\" style=\"margin-top:10px\">"
        "<button type=\"submit\" class=\"secondary\">Skip for now and open dashboard</button>"
        "</form>"
        "</main></body></html>"
    )
    return html_doc
