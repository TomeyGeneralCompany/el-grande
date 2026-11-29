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
<div>Saved call-sheet contacts and public Chamber directory discoveries · stored in local SQLite</div></header>
<main><div class="cards"><div class="card"><strong>"""+str(total)+"""</strong>prospects</div>
<div class="card"><strong>"""+str(emails)+"""</strong>public emails</div>
<div class="card"><strong>"""+str(phones)+"""</strong>public phone numbers</div></div>
<section><strong>Find more Manistee businesses</strong><p class="hint">Scan the public Chamber member directory in resumable batches of 100.
Use the button again to continue through later members.
El Grande keeps county ZIP matches eligible for outreach, flags other locations for review,
then visits public business websites to find published emails and prepare local Qwen drafts.
The scan does not send email; automatic sending remains governed by your Email outreach setting.</p>
<div class="actions"><button id="discover" onclick="discoverBusinesses()">Scan next Chamber batch and find emails</button>
<button id="prepare" onclick="prepareContacts()">Check and draft saved emails</button></div>
<strong>Email workflow</strong><p class="hint">Save your SMTP/IMAP account and sender identity in
<a href="http://127.0.0.1:8765/settings#outreach-email">El Grande Settings</a>. Then prepare the listed emails:
the app checks syntax and mail-domain DNS, qualifies the record, and asks local Qwen to draft a
three-step sequence. Preparation never sends. Review drafts and test delivery first; the campaign timer
respects the daily cap, reply pause and opt-out suppression.</p>
<div class="actions">
<a href="/outreach">Open email campaigns</a><a href="/terminal">View run progress</a>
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
function prepareContacts(){return startJob('prepare','/api/prospects/prepare',
'Checking saved emails and preparing local Qwen drafts…')}
function discoverBusinesses(){return startJob('discover','/api/prospects/discover',
'Scanning Chamber listings, business websites and public emails…')}</script></html>"""
