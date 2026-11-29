"""Local screen for the installed Manistee County starter contact list."""
import html
import json
from datetime import datetime

from flask import Blueprint, Response, redirect

from storage import store

bp = Blueprint("prospects", __name__)


@bp.route("/email-drafts")
def email_drafts_page():
    with store.connect() as conn:
        cur = conn.execute(
            """SELECT place_key,name,email,category,website,website_text,
                      llm_emails,email_review_status
               FROM leads WHERE llm_emails IS NOT NULL ORDER BY name"""
        )
        columns = [d[0] for d in cur.description]
        rows = [dict(zip(columns, row)) for row in cur.fetchall()]
    cards = "".join(_draft_card(row) for row in rows)
    if not cards:
        cards = "<section>No Qwen draft previews yet. Use “Check and draft saved emails” on the prospects page.</section>"
    return Response("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Qwen email previews | El Grande</title><style>
body{margin:0;background:#101512;color:#edf5f0;font:15px/1.55 system-ui,sans-serif}
header,main{max-width:1100px;margin:auto;padding:22px}header{background:#164c48}
a{color:#71ddd0}section,.draft{background:#1a2521;border:1px solid #33463f;
border-radius:12px;padding:18px;margin:16px 0}h1,h2,h3{line-height:1.2}
.muted{color:#bed0c7;font-size:13px}.email{background:#fff;color:#111;
border-radius:8px;padding:18px;margin:12px 0;max-width:650px}
.email p{white-space:pre-wrap;margin:0 0 14px}.pass{color:#78e0a7}
button{background:#0c9d91;color:white;border:0;border-radius:8px;padding:12px 16px;
font-weight:700;cursor:pointer}.status{font-weight:700}
</style><header><h1>Qwen email previews</h1>
<p>Every draft is generated locally, checked paragraph by paragraph, and held for review.
Nothing is sent while drafting. A sequence must be approved here before it can enter the send queue.</p>
<a href="/prospects">Back to Manistee County prospects</a></header><main>"""+cards+"""</main></html>""",
                    mimetype="text/html")


def _draft_card(row):
    esc = lambda value: html.escape(str(value or ""), quote=True)
    try:
        draft = json.loads(row.get("llm_emails") or "")
    except (json.JSONDecodeError, TypeError):
        return "<section>Blocked: the saved preview is not valid JSON.</section>"
    gates = draft.get("gate_checklist") or {}
    names = (
        ("evidence_quotes_verified", "Research quotes match saved website text"),
        ("all_three_emails_have_greeting", "All three emails have a polite greeting"),
        ("all_three_emails_thank_reader", "All three thank the reader"),
        ("all_three_identify_business_and_services", "All three identify All by Devoll and its services"),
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
                        ("greeting","thanks","business_intro","tailored_benefit","invitation"))
        steps_html.append(
            '<div class="email"><h3>'+f"Email {index}: "+esc(step.get("subject"))+
            "</h3>"+parts+"</div>"
        )
    status = row.get("email_review_status") or draft.get("review_status") or "pending"
    approve = ""
    if status == "pending" and draft.get("gates_passed") is True:
        approve = ('<form method="post" action="/email-drafts/'+esc(row["place_key"])+'/approve">'
                   '<button type="submit">Approve this sequence for the send queue</button></form>')
    source = research.get("source_url")
    if not isinstance(source, str) or not source.lower().startswith(("https://", "http://")):
        source = ""
    source_html = ('<a href="'+esc(source)+'" target="_blank" rel="noreferrer">Research source</a>'
                   if source else "No website URL saved")
    return ('<article class="draft"><h2>'+esc(row.get("name"))+
            '</h2><div class="muted">'+esc(row.get("category"))+" · "+
            esc(row.get("email"))+" · Review status: <span class='status'>"+
            esc(status)+"</span></div><h3>Controller gate checklist</h3><ul>"+
            checklist+"</ul><h3>Saved business research</h3><p>"+source_html+
            "</p><ul>"+evidence+"</ul>"+ "".join(steps_html)+approve+"</article>")


@bp.route("/email-drafts/<path:place_key>/approve", methods=["POST"])
def approve_email_draft(place_key):
    lead = None
    with store.connect() as conn:
        lead = store.lead_row(conn, place_key)
        if not lead:
            return Response("Prospect not found.", status=404)
        try:
            draft = json.loads(lead.get("llm_emails") or "")
        except (json.JSONDecodeError, TypeError):
            return Response("Draft is not valid JSON and cannot be approved.", status=409)
        from enrichment.llm_writer import validate_saved_draft
        if not validate_saved_draft(lead, draft, lead.get("website_text") or ""):
            return Response("The saved research or email content failed revalidation; regenerate it before approval.", status=409)
        store.set_email_review_status(
            conn, place_key, "approved",
            datetime.now().astimezone().isoformat(timespec="seconds"))
    return redirect("/email-drafts", code=303)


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
<a href="/outreach">Open email campaigns</a><a href="/email-drafts">Review Qwen email previews</a><a href="/terminal">View run progress</a>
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
