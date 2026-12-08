"""Lightweight readiness checks for business setup, email, local Qwen AI, and sending."""
import html
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit


def _probe_json(url, headers=None, timeout=0.6):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read(65536).decode("utf-8", errors="replace"))


def _check_local_ai(settings, live=True):
    model = (settings.get("EL_GRANDE_QWEN_MODEL")
             or os.environ.get("EL_GRANDE_QWEN_MODEL")
             or "qwen3:4b").strip()
    if not live or os.environ.get("EL_GRANDE_SKIP_LIVE_CHECKS") == "1":
        return {"key": "qwen", "label": "Local Qwen AI", "ok": None,
                "detail": f"Model configured: {model}"}

    ctrl_url = (settings.get("EL_GRANDE_CONTROLLER_URL")
                or os.environ.get("EL_GRANDE_CONTROLLER_URL")
                or "http://127.0.0.1:8766").rstrip("/")
    token = (settings.get("EL_GRANDE_CONTROLLER_TOKEN")
             or os.environ.get("EL_GRANDE_CONTROLLER_TOKEN")
             or "").strip()
    headers = {"Authorization": "Bearer " + token} if token else {}

    try:
        status, payload = _probe_json(ctrl_url + "/health", headers=headers, timeout=0.6)
        if status == 200 and isinstance(payload, dict) and payload.get("ok"):
            reported_model = payload.get("model") or model
            if payload.get("ollama_ok") is False:
                return {"key": "qwen", "label": "Local Qwen AI", "ok": False,
                        "detail": f"Controller is up, but Ollama/{reported_model} is not ready. Run: ollama pull {reported_model}"}
            return {"key": "qwen", "label": "Local Qwen AI", "ok": True,
                    "detail": f"Ready ({reported_model} via local controller)"}
    except (OSError, ValueError, urllib.error.URLError):
        pass

    # Controller unreachable — check if Ollama itself is running to give sharper guidance.
    ollama_chat = (settings.get("EL_GRANDE_OLLAMA_URL")
                   or os.environ.get("EL_GRANDE_OLLAMA_URL")
                   or "http://127.0.0.1:11434/api/chat")
    parsed = urlsplit(ollama_chat)
    tags_url = f"{parsed.scheme or 'http'}://{parsed.netloc or '127.0.0.1:11434'}/api/tags"
    try:
        status, payload = _probe_json(tags_url, timeout=0.5)
        if status == 200 and isinstance(payload, dict):
            names = [str(m.get("name", "")) for m in payload.get("models", []) if isinstance(m, dict)]
            has_model = any(name == model or name.startswith(model + ":") or model.split(":")[0] == name.split(":")[0] for name in names)
            if has_model:
                return {"key": "qwen", "label": "Local Qwen AI", "ok": False,
                        "detail": f"Ollama has {model}, but the El Grande controller service is stopped."}
            return {"key": "qwen", "label": "Local Qwen AI", "ok": False,
                    "detail": f"Ollama is running, but {model} is not downloaded yet. Run: ollama pull {model}"}
    except (OSError, ValueError, urllib.error.URLError):
        pass

    return {"key": "qwen", "label": "Local Qwen AI", "ok": False,
            "detail": f"Offline — start Ollama and ensure {model} is pulled (ollama pull {model})."}


def check(settings, live=True):
    """Return readiness checklist items for setup and settings screens."""
    settings = settings or {}
    biz_ok = bool(
        settings.get("OUTREACH_BUSINESS_NAME", "").strip()
        and settings.get("OUTREACH_FROM_NAME", "").strip()
        and settings.get("OUTREACH_WEBSITE", "").strip()
    )
    email_ok = bool(
        settings.get("SMTP_EMAIL", "").strip()
        and settings.get("SMTP_APP_PASSWORD", "").strip()
    )
    autosend = settings.get("OUTREACH_AUTOSEND_ENABLED", "0") == "1"
    daily_cap = (settings.get("OUTREACH_DAILY_SEND_CAP") or "20").strip()

    return [
        {
            "key": "identity",
            "label": "Business identity",
            "ok": biz_ok,
            "detail": (
                f"{settings.get('OUTREACH_BUSINESS_NAME')} ({settings.get('OUTREACH_WEBSITE')})"
                if biz_ok else "Enter business name, sender name, and website."
            ),
        },
        {
            "key": "email",
            "label": "Email account",
            "ok": email_ok,
            "detail": (
                f"Configured for {settings.get('SMTP_EMAIL')}"
                if email_ok else "Add sending email address and app password."
            ),
        },
        _check_local_ai(settings, live=live),
        {
            "key": "autosend",
            "label": "Automatic sending",
            "ok": True,
            "detail": f"Enabled (auto-research, drafting, and sending up to {daily_cap}/day)" if autosend else "Paused (safe default until you enable it)",
        },
        {
            "key": "dialer",
            "label": "Power dialer bridge",
            "ok": True if (
                settings.get("TWILIO_ACCOUNT_SID", "").strip()
                and settings.get("TWILIO_AUTH_TOKEN", "").strip()
                and settings.get("TWILIO_FROM_NUMBER", "").strip()
                and (settings.get("OUTREACH_DIALER_AGENT_PHONE", "").strip() or settings.get("OUTREACH_PHONE", "").strip())
            ) else None,
            "detail": (
                f"Ready ({settings.get('TWILIO_FROM_NUMBER', '').strip()} -> "
                f"{(settings.get('OUTREACH_DIALER_AGENT_PHONE') or settings.get('OUTREACH_PHONE', '')).strip()})"
                if (
                    settings.get("TWILIO_ACCOUNT_SID", "").strip()
                    and settings.get("TWILIO_AUTH_TOKEN", "").strip()
                    and settings.get("TWILIO_FROM_NUMBER", "").strip()
                    and (settings.get("OUTREACH_DIALER_AGENT_PHONE", "").strip() or settings.get("OUTREACH_PHONE", "").strip())
                )
                else "Optional — add your Twilio account details and phone number in Settings for click-to-bridge calling."
            ),
        },
    ]


def render_html(settings, live=True):
    """Render a compact readiness checklist card."""
    items = check(settings, live=live)
    cards = []
    for item in items:
        if item["ok"] is True:
            badge = '<span style="color:#1b7a58;font-weight:700">✓ Ready</span>'
        elif item["ok"] is False:
            badge = '<span style="color:#b45309;font-weight:700">! Attention</span>'
        else:
            badge = '<span style="color:#4f6462;font-weight:700">• Info</span>'
        cards.append(
            '<div style="border:1px solid #d5e0de;border-radius:8px;padding:10px 12px;background:#fafcfb">'
            f'<div style="display:flex;justify-content:space-between;gap:8px;align-items:center">'
            f'<strong>{html.escape(item["label"])}</strong>{badge}</div>'
            f'<div style="font-size:13px;color:#4f6462;margin-top:4px">{html.escape(item["detail"])}</div>'
            '</div>'
        )
    android_ai_actions = ""
    if os.environ.get("EL_GRANDE_EMBEDDED") == "1":
        android_ai_actions = (
            '<p class="hint" style="margin:12px 0 0">'
            'On Android, install the community Ollama Server companion, open it, and pull '
            '<code>qwen3:4b</code>. El Grande starts its own local Qwen controller; '
            'the companion supplies the on-device Ollama engine.</p>'
            '<p style="display:flex;flex-wrap:wrap;gap:10px;margin:10px 0 0">'
            '<a href="https://github.com/sunshine0523/OllamaServer/releases/latest" '
            'style="display:inline-block;padding:10px 14px;border-radius:8px;background:#176961;color:#fff;font-weight:700;text-decoration:none">'
            'Download community Ollama Server for Android</a>'
            '<a href="https://ollama.com/library/qwen3:4b" '
            'style="display:inline-block;padding:10px 14px;border:1px solid #176961;border-radius:8px;color:#176961;font-weight:700;text-decoration:none">'
            'Qwen3 4B model</a>'
            '<a href="/settings#readiness-checklist" '
            'style="display:inline-block;padding:10px 14px;border:1px solid #176961;border-radius:8px;color:#176961;font-weight:700;text-decoration:none">'
            'Check Ollama + Qwen again</a></p>'
        )
    return (
        '<section id="readiness-checklist"><h2>System readiness</h2>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px">'
        + "".join(cards)
        + '</div>' + android_ai_actions + '</section>'
    )
