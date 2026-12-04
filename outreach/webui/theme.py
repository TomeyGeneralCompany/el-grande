"""Shared El Grande gold-and-teal branding for Outreach & Prospects screens.

Presentation only: mirrors integrations/all_by_devoll/mavis_theme.py so
Prospects, Power Dialer, Email Drafts, Campaigns, Discovery, and Run Log
share the exact same gold (#e09915), teal (#00beb6 / #00c4bf), crisp white,
and red parent-mark (#c9031e) house style as the rest of El Grande.
"""
from __future__ import annotations

EL_GRANDE_CSS = r"""
:root {
  color-scheme: dark;
  --app-red: #e09915;
  --app-red-deep: #cf870e;
  --panel-teal: #00c4bf;
  --panel-teal-card: #00beb6;
  --panel-teal-deep: #009e9a;
  --btn-teal: #00a9a2;
  --btn-teal-hover: #008e87;
  --input-teal: #008f8b;
  --logo-red: #c9031e;
  --white: #ffffff;
  --white-line: rgba(255,255,255,.55);
  --white-muted: rgba(255,255,255,.92);
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: #e09915;
  color: #fff;
  font-family: system-ui, -apple-system, "Segoe UI", Arial, sans-serif;
  font-size: 16px;
  line-height: 1.45;
}
a, a:visited { color: #fff; text-decoration: underline; text-underline-offset: 2px; }
a:hover { color: #fff; opacity: .92; }
h1, h2, h3, h4, th, label, b, strong, summary, small { color: #fff; }
h1 { margin: 0 0 6px; font-size: 32px; font-weight: 800; line-height: 1.15; letter-spacing: 0; }
h2 { margin: 0 0 10px; font-size: 21px; font-weight: 750; line-height: 1.2; }
h3 { margin: 0 0 8px; font-size: 17px; font-weight: 700; line-height: 1.25; }
code {
  background: rgba(0, 118, 114, .65);
  color: #fff;
  padding: 2px 6px;
  border-radius: 5px;
  border: 1px solid rgba(255,255,255,.35);
  font-size: 0.92em;
}
hr.eg-rule {
  border: 0;
  border-top: 1px solid rgba(255,255,255,.55);
  margin: 16px 0;
}

/* Top El Grande navigation bar */
.eg-nav {
  background: #e09915;
  border-bottom: 1px solid rgba(255,255,255,.85);
  padding: 12px 20px;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  font-size: 14px;
}
.eg-brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  margin-right: 10px;
  text-decoration: none;
  color: #fff;
}
.eg-brand:hover { text-decoration: none; opacity: 1; }
.eg-mark {
  width: 38px;
  height: 38px;
  flex: 0 0 38px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 2px solid #fff;
  border-radius: 50%;
  background: #c9031e;
  color: #fff;
  font-family: Georgia, serif;
  font-weight: 700;
  font-size: 14px;
  letter-spacing: .04em;
  box-shadow: 0 0 0 2px #00c4bf inset;
}
.eg-nav strong {
  color: #fff;
  font-size: 20px;
  font-weight: 800;
  letter-spacing: .02em;
}
.eg-nav a:not(.eg-brand) {
  background: #00beb6;
  color: #fff;
  text-decoration: none;
  padding: 8px 13px;
  border-radius: 9px;
  font-weight: 700;
  border: 1px solid rgba(255,255,255,.45);
  transition: background .12s ease;
}
.eg-nav a:not(.eg-brand):hover {
  background: #009f99;
  text-decoration: none;
}
.eg-nav a:not(.eg-brand).active {
  background: #008e87;
  border-color: #fff;
  box-shadow: 0 0 0 1px #fff inset;
}

/* Page header & main shell */
header, main {
  max-width: 1280px;
  margin: 0 auto;
  padding: 20px;
}
header {
  background: #e09915;
  color: #fff;
  border-bottom: 1px solid rgba(255,255,255,.75);
  padding-top: 22px;
  padding-bottom: 18px;
}
header p, header div {
  margin: 4px 0 0;
  color: #fff;
}
main {
  padding-top: 20px;
  padding-bottom: 36px;
}
.muted, .hint {
  color: rgba(255,255,255,.92);
  font-size: 13.5px;
}

/* Teal panels, cards, stats, banners */
.cards, .stats {
  display: flex;
  gap: 14px;
  flex-wrap: wrap;
  margin: 0 0 18px;
}
.card, section, .stat, .draft, .banner {
  background: #00beb6;
  color: #fff;
  border: 0;
  border-radius: 10px;
  padding: 18px 20px;
  box-shadow: none;
}
section, .card, .draft {
  margin: 16px 0;
}
.cards .card, .stats .stat {
  margin: 0;
  min-width: 145px;
  flex: 1 1 150px;
  padding: 16px 18px;
}
.card strong, .stat strong {
  display: block;
  font-size: 27px;
  line-height: 1.15;
  color: #fff;
}
section > strong {
  font-size: 19px;
}
.banner {
  margin-bottom: 16px;
  border: 1px solid rgba(255,255,255,.65);
  background: #00a9a2;
}
.banner.warn {
  background: #009e9a;
  border-color: #fff;
}
.subcard {
  background: #009e9a;
  border: 1px solid rgba(255,255,255,.45);
  border-radius: 9px;
  padding: 12px 14px;
  margin: 10px 0;
}

/* Grids & rows */
.grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(300px, .85fr);
  gap: 18px;
  align-items: start;
}
@media (max-width: 900px) {
  .grid { grid-template-columns: 1fr; }
}
.row, .actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
}
.actions { margin: 14px 0; }
.fields, .preview-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 12px;
  margin: 12px 0;
}
label {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 13.5px;
  font-weight: 600;
  color: #fff;
}

/* Buttons */
button, .btn, .action, button[type=submit] {
  background: #00a9a2;
  color: #fff;
  border: 1px solid rgba(255,255,255,.85);
  border-radius: 7px;
  padding: 10px 15px;
  font: inherit;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
  text-decoration: none;
  display: inline-block;
  line-height: 1.25;
}
button:hover, .btn:hover, .action:hover {
  background: #008e87;
  color: #fff;
  text-decoration: none;
}
button:disabled, .btn:disabled {
  opacity: .55;
  cursor: not-allowed;
}
button.secondary, .btn.secondary {
  background: #008f8b;
  border-color: rgba(255,255,255,.78);
}
button.secondary:hover, .btn.secondary:hover {
  background: #007975;
}
button.danger, .btn.danger {
  background: #c9031e;
  border-color: rgba(255,255,255,.88);
}
button.danger:hover, .btn.danger:hover {
  background: #a40218;
}

/* Inputs, selects, textareas */
input[type=text], input[type=url], input[type=email], input[type=number],
input[type=datetime-local], input[type=file], select, textarea {
  width: 100%;
  background: #008f8b;
  color: #fff;
  border: 1px solid rgba(255,255,255,.78);
  border-radius: 7px;
  padding: 9px 11px;
  font: inherit;
}
input::placeholder, textarea::placeholder {
  color: rgba(255,255,255,.82);
}
select option {
  background: #008f8b;
  color: #fff;
}
input[type=checkbox], input[type=radio] {
  accent-color: #c90028;
  width: auto;
}
input:focus-visible, select:focus-visible, textarea:focus-visible,
button:focus-visible, .btn:focus-visible, a:focus-visible, summary:focus-visible {
  outline: 3px solid #fff;
  outline-offset: 2px;
}
textarea { min-height: 76px; resize: vertical; }
textarea.csv-box {
  min-height: 92px;
  font: 13px/1.45 ui-monospace, SFMono-Regular, Menlo, monospace;
}

/* Tables */
.table {
  background: #00beb6;
  border-radius: 10px;
  padding: 6px 12px 12px;
  overflow: auto;
  max-height: 68vh;
  margin-top: 16px;
}
table {
  width: 100%;
  border-collapse: collapse;
  color: #fff;
  font-size: 14px;
}
th, td {
  text-align: left;
  padding: 10px 9px;
  border-bottom: 1px solid rgba(255,255,255,.55);
  vertical-align: top;
}
thead th, th {
  position: sticky;
  top: 0;
  background: #009e9a;
  color: #fff;
  font-weight: 750;
  z-index: 1;
}

/* Details / Disclosure */
details { margin-top: 10px; }
details summary {
  cursor: pointer;
  font-weight: 700;
  color: #fff;
  padding: 6px 0;
}

/* Email preview & controller drafts */
.preview-email {
  background: #009e9a;
  border: 1px solid rgba(255,255,255,.55);
  border-radius: 10px;
  padding: 16px;
  margin: 14px 0;
}
.preview-email pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: #fff;
  color: #111;
  padding: 16px;
  border-radius: 8px;
  border: 1px solid rgba(255,255,255,.8);
}
.preview-email iframe {
  width: 100%;
  height: 600px;
  border: 1px solid rgba(255,255,255,.8);
  border-radius: 8px;
  background: #fff;
}
.preview-services, .pass {
  color: #fff;
  font-weight: 700;
}
.preview-result { margin-top: 18px; }
.email {
  background: #fff;
  color: #111;
  border-radius: 8px;
  padding: 18px;
  margin: 12px 0;
  max-width: 680px;
}
.email h3, .email p, .email strong { color: #111; }
.email a { color: #007975; }
.email p { white-space: pre-wrap; margin: 0 0 14px; }
.status { font-weight: 750; }

/* Power Dialer specifics */
.lead-title { font-size: 23px; font-weight: 800; margin-bottom: 4px; color: #fff; }
.lead-phone { font-size: 21px; font-weight: 800; color: #fff; letter-spacing: .02em; margin: 6px 0; }
.points { margin: 10px 0 0 18px; padding: 0; }
.points li { margin-bottom: 6px; }
.disp-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin: 10px 0;
}
@media (max-width: 560px) {
  .disp-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.disp-btn {
  background: #009e9a;
  border: 1px solid rgba(255,255,255,.78);
  padding: 9px 10px;
  font-size: 13px;
  text-align: center;
}
.disp-btn:hover { background: #008581; }
.disp-btn.selected {
  background: #e09915;
  border: 2px solid #fff;
  color: #fff;
}
.queue-list {
  max-height: 540px;
  overflow: auto;
  background: #009e9a;
  border: 1px solid rgba(255,255,255,.55);
  border-radius: 8px;
}
.queue-item {
  padding: 11px 13px;
  border-bottom: 1px solid rgba(255,255,255,.35);
  cursor: pointer;
  display: flex;
  justify-content: space-between;
  gap: 10px;
  align-items: center;
}
.queue-item:hover, .queue-item.active {
  background: #008581;
}
.queue-item strong { display: block; color: #fff; }
.badge {
  display: inline-block;
  font-size: 12px;
  font-weight: 700;
  padding: 3px 9px;
  border-radius: 7px;
  background: #008581;
  color: #fff;
  border: 1px solid rgba(255,255,255,.55);
}
.status-bar {
  padding: 10px 13px;
  border-radius: 8px;
  background: #008f8b;
  border: 1px solid rgba(255,255,255,.65);
  margin: 12px 0;
  font-weight: 700;
  color: #fff;
}

/* Live run log */
pre.log {
  background: #00736f;
  border: 1px solid rgba(255,255,255,.55);
  border-radius: 10px;
  padding: 14px;
  min-height: 240px;
  max-height: 520px;
  overflow: auto;
  font: 13px/1.45 ui-monospace, SFMono-Regular, Menlo, monospace;
  white-space: pre-wrap;
  word-break: break-word;
  color: #fff;
}

@media (max-width: 640px) {
  h1 { font-size: 25px; }
  .eg-nav { padding: 10px 14px; gap: 7px; }
  .eg-nav a:not(.eg-brand) { padding: 6px 10px; font-size: 13px; }
  header, main { padding: 14px; }
  .card, section, .stat, .draft, .banner { padding: 14px; }
}
"""


def nav_bar(active: str) -> str:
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
    brand = (
        '<a href="http://127.0.0.1:8765/" class="eg-brand" aria-label="El Grande Dashboard">'
        '<span class="eg-mark" aria-hidden="true">EG</span>'
        '<strong>EL GRANDE</strong>'
        '</a>'
    )
    return f'<nav class="eg-nav" aria-label="El Grande navigation">{brand}{items}</nav>'
