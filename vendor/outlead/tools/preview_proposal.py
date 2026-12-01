#!/usr/bin/env python3
"""Run the same no-send proposal preview used by the local Prospects page."""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def _ensure_controller_client_path() -> None:
    import sys
    from pathlib import Path
    here = Path(__file__).resolve()
    for parent in (*here.parents, Path("/opt/el-grande")):
        candidate = parent / "integrations" / "all_by_devoll"
        if (candidate / "controller_client.py").is_file():
            text = str(candidate)
            if text not in sys.path:
                sys.path.insert(0, text)
            break

_ensure_controller_client_path()
from controller_client import controller_health  # noqa: E402


def render_summary(result: dict) -> str:
    """Create a GitHub Actions summary with untrusted content HTML-escaped."""
    esc = lambda value: html.escape(str(value or ""), quote=True)
    lines = [
        "<h1>El Grande website email preview</h1>",
        "<p><strong>Preview engine:</strong> Laptop's local Qwen controller.</p>",
        f"<p><strong>Business:</strong> {esc(result.get('name'))}<br>",
        f"<strong>Website:</strong> {esc(result.get('website'))}</p>",
    ]
    recipient = result.get("recipient")
    if recipient:
        recipient_source = result.get("recipient_source")
        source_url = result.get("recipient_source_url")
        if recipient_source == "provided":
            source_label = " (manual preview override)"
        elif source_url:
            source_label = (f' (found on <a href="{esc(source_url)}" '
                            f'target="_blank" rel="noreferrer">source page</a>)')
        else:
            source_label = " (found on the website)" if recipient_source else ""
        lines.append(f"<p><strong>Recipient:</strong> {esc(recipient)}{source_label}</p>")
    else:
        lines.append("<p><strong>Recipient:</strong> no public email found on the scanned site</p>")
    lines.extend(["<h2>Website evidence</h2>", "<ul>"])
    for fact in result.get("research", []):
        if isinstance(fact, dict):
            lines.append(f"<li>{esc(fact.get('quote'))}</li>")
    lines.extend(["</ul>", "<h2>Controller service-fit assessment</h2>", "<ul>"])
    for fit in result.get("service_fits", []):
        if isinstance(fit, dict):
            lines.append(f"<li><strong>{esc(fit.get('service_id'))}:</strong> "
                         f"{esc(fit.get('reason'))}</li>")
    lines.extend(["</ul>", "<h2>Controller gate checklist</h2>", "<ul>"])
    for gate, passed in (result.get("gates") or {}).items():
        lines.append(f"<li><strong>{'PASS' if passed is True else 'FAIL'}</strong> — "
                     f"{esc(gate.replace('_', ' '))}</li>")
    lines.append("</ul>")
    for email_data in result.get("emails", []):
        lines.extend([
            f"<details><summary>Email {int(email_data.get('number') or 0)} — "
            f"{esc(email_data.get('subject'))}</summary>",
            f"<p><strong>Subject:</strong> {esc(email_data.get('subject'))}</p>",
        ])
        if recipient:
            lines.append(f"<p><strong>To (display only):</strong> {esc(recipient)}</p>")
        services = email_data.get("services") or []
        lines.append("<p><strong>Controller-selected services:</strong> "
                     + esc(", ".join(services)) + "</p>")
        lines.extend(["<pre>", esc(email_data.get("body")), "</pre></details>"])
    return "\n".join(lines) + "\n"


def generate_preview(website: str, name: str = "", category: str = "",
                     recipient: str = "") -> dict:
    """Invoke the same local endpoint as the installed UI; it never sends."""
    from flask import Flask
    from webui.prospects import bp

    controller_health()
    app = Flask("el-grande-github-preview")
    app.register_blueprint(bp)
    response = app.test_client().post("/api/prospects/preview-proposal", json={
        "website": website, "name": name, "category": category,
        "recipient": recipient,
    })
    result = response.get_json(silent=True) or {}
    if response.status_code != 200 or result.get("ok") is not True:
        raise RuntimeError(result.get("error") or f"Preview failed with HTTP {response.status_code}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--website", required=True)
    parser.add_argument("--name", default="")
    parser.add_argument("--category", default="")
    parser.add_argument("--recipient", default="")
    args = parser.parse_args()
    try:
        summary = render_summary(generate_preview(
            args.website, args.name, args.category, args.recipient))
    except Exception as exc:
        print(f"Website email preview failed: {exc}",
              file=sys.stderr)
        return 1
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as output:
            output.write(summary)
        print("Preview written to this GitHub Actions run's Summary tab.")
    else:
        print(summary, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
