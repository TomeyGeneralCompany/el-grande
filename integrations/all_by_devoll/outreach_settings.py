"""Rendered settings for the local prospecting and email outreach service."""
import html


def _field(settings, key, label, kind="text", hint="", secret=False):
    defaults = {"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587",
                "IMAP_HOST": "imap.gmail.com", "IMAP_PORT": "993"}
    value = settings.get(key, defaults.get(key, ""))
    shown = "" if secret else html.escape(str(value), quote=True)
    placeholder = "Saved — leave blank to keep" if secret and value else ""
    extra = f"<small>{hint}</small>" if hint else ""
    return (f'<label>{label}<input name="{key}" type="{kind}" '
            f'value="{shown}" placeholder="{placeholder}" autocomplete="off">'
            f'{extra}</label>')


def section(settings):
    """Return the email outreach configuration panel."""
    configured = bool(settings.get("SMTP_EMAIL") and settings.get("SMTP_APP_PASSWORD"))
    state = "Email account configured" if configured else "Email account needs setup"
    identity = (settings.get("OUTREACH_FROM_NAME") and
                settings.get("OUTREACH_BUSINESS_NAME") and
                settings.get("OUTREACH_WEBSITE"))
    auto = settings.get("OUTREACH_AUTOSEND_ENABLED", "0") == "1"
    selected_on = " selected" if auto else ""
    selected_off = "" if auto else " selected"
    options = ('<option value="0"' + selected_off + '>Paused</option>'
               '<option value="1"' + selected_on + '>Enabled</option>')
    identity_state = (" · sender identity ready" if identity
                      else " · finish the sender identity before sending")

    return (
        '<section id="outreach-email"><h2>Email outreach</h2>'
        '<p class="muted">Configure the sender mailbox and contact details for the fixed email template. '
        'The controller writes the introduction, service list, contact invitation, closing, operator signature, '
        'and embedded logo. Qwen writes only the researched service-benefit paragraph. Prospect records, '
        'campaign drafts, reply handling, opt-outs, and paced follow-ups are managed in the local Outreach app.</p>'
        '<p class="notice">' + html.escape(state + identity_state) + '</p>'
        '<details class="details" open><summary>' +
        ("Edit email setup" if configured else "Set up email outreach") +
        '</summary><form method="post" action="/settings/save-outreach">' +
        _field(settings, "SMTP_EMAIL", "Sending email address", "email") +
        _field(settings, "SMTP_APP_PASSWORD", "Email app password", "password",
               "Use a mailbox app password or provider login token; never use your normal account password.", True) +
        _field(settings, "TEST_SEND_ADDRESS", "Send test messages only to this address", "email") +
        '<div class="fields">' +
        _field(settings, "SMTP_HOST", "SMTP server") +
        _field(settings, "SMTP_PORT", "SMTP port", "number") +
        _field(settings, "IMAP_HOST", "IMAP server") +
        _field(settings, "IMAP_PORT", "IMAP port", "number") +
        '</div><h3>Sender identity</h3>' +
        _field(settings, "OUTREACH_FROM_NAME", "Your name") +
        _field(settings, "OUTREACH_TITLE", "Your title") +
        _field(settings, "OUTREACH_BUSINESS_NAME", "Business name") +
        _field(settings, "OUTREACH_PHONE", "Business phone number (optional)", "tel",
               "Included in the contact block when provided; email and website work without it.") +
        _field(settings, "OUTREACH_CONTACT_EMAIL", "Public business email", "email",
               "Defaults to the sending email address when left blank.") +
        _field(settings, "OUTREACH_WEBSITE", "Business website") +
        _field(settings, "OUTREACH_BOOKING_URL", "Booking or contact link", "url") +
        '<h3>What the campaign offers</h3>' +
        _field(settings, "OUTREACH_WHAT_YOU_SELL", "Service or offer") +
        _field(settings, "OUTREACH_ANGLE", "Reason a prospect may need it") +
        _field(settings, "OUTREACH_REPLY_NOTE", "Email footer and opt-out instructions") +
        '<p class="hint">Preparation checks the contact, then the controller assesses website evidence and service fit. '
        'The controller fills a fixed template for the greeting, thanks, All by Devoll service summary, and contact block. '
        'Qwen receives only the bounded research packet and writes the business-specific service-benefit paragraph. '
        'Each section and the full sequence must pass the controller gates before it is eligible for automatic sending. There is no per-email '
        'approval step. When enabled, the background timer sends due emails within the daily cap. Any reply pauses '
        'the sequence; an opt-out suppresses that address. New installations keep sending paused until you enable it.</p>'
        '<label>Automatic campaign sending<select name="OUTREACH_AUTOSEND_ENABLED">' +
        options +
        '</select></label><button type="submit">Save email and outreach settings</button></form>'
        '<p><a href="http://127.0.0.1:5050/prospects">Open Manistee prospects</a></p>'
        '<p><a href="http://127.0.0.1:5050/email-drafts">View Qwen controller gate results</a></p>'
        '<p><a href="http://127.0.0.1:5050/outreach/sender">Review email sends and test delivery</a></p>'
        '</details></section>'
    )
