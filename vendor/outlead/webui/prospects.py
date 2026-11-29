"""Local screen for the installed Manistee County starter contact list."""
import html

from flask import Blueprint, Response

from storage import store

bp = Blueprint("prospects", __name__)


@bp.route("/prospects")
def prospects_page():
    with store.connect() as conn:
        rows = store.initial_contacts(conn)
    email_count = sum(bool(row["email"]) for row in rows)
    phone_count = sum(bool(row["phone"]) for row in rows)
    body = "".join(_row(row) for row in rows)
    return Response(_page(body, len(rows), email_count, phone_count),
                    mimetype="text/html")


def _row(contact):
    esc = lambda value: html.escape(str(value or ""), quote=True)
    email = (f'<a href="mailto:{esc(contact["email"])}">{esc(contact["email"])}</a>'
             if contact["email"] else "—")
    phone = (f'<a href="tel:{esc(contact["phone"])}">{esc(contact["phone"])}</a>'
             if contact["phone"] else "—")
    return ("<tr><td><strong>"+esc(contact["name"])+"</strong></td><td>"+
            esc(contact["address"])+"</td><td>"+email+"</td><td>"+phone+
            "</td><td>"+esc(contact["fit_reason"])+"</td><td>"+
            esc(contact["email_status"] or "Not checked")+"</td></tr>")


def _page(rows, total, emails, phones):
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
</style><header><h1>Manistee County prospects</h1>
<div>Initial list from your saved call sheet · contacts stay in the local SQLite database</div></header>
<main><div class="cards"><div class="card"><strong>"""+str(total)+"""</strong>prospects</div>
<div class="card"><strong>"""+str(emails)+"""</strong>public emails</div>
<div class="card"><strong>"""+str(phones)+"""</strong>public phone numbers</div></div>
<section><strong>Email workflow</strong><p class="hint">Save your SMTP/IMAP account and sender identity in
<a href="http://127.0.0.1:8765/settings#outreach-email">El Grande Settings</a>. Then prepare the listed emails:
the app checks syntax and mail-domain DNS, qualifies the record, and asks local Qwen to draft a
three-step sequence. Preparation never sends. Review the generated drafts and test delivery first;
then enable automatic email sending in Settings to start the paced campaign. The existing daily cap,
reply pause and opt-out suppression remain active.</p>
<div class="actions"><button id="prepare" onclick="prepareContacts()">Verify emails and draft with local Qwen</button>
<a href="/outreach">Open email campaigns</a><a href="/terminal">View run progress</a>
<a href="/">Open prospecting</a></div>
<p id="status" class="hint" aria-live="polite"></p></section>
<div class="table"><table><thead><tr><th>Business</th><th>Area</th><th>Public email</th>
<th>Public phone</th><th>Initial service focus</th><th>Email check</th></tr></thead>
<tbody>"""+rows+"""</tbody></table></div></main>
<script>async function prepareContacts(){const b=document.getElementById('prepare');
const s=document.getElementById('status');b.disabled=true;s.textContent='Starting local verification and Qwen drafting…';
try{const r=await fetch('/api/prospects/prepare',{method:'POST'});
const d=await r.json();if(!r.ok)throw new Error(d.error||'Could not start preparation.');
s.textContent='Preparation started. Follow progress on the Outreach terminal.';
}catch(e){s.textContent=e.message;b.disabled=false}}</script></html>"""
