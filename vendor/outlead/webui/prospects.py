"""Local screen for the installed Manistee County starter contact list."""
import html
import json

from flask import Blueprint, Response, jsonify, request

from config import TEST_SEND_ADDRESS
from enrichment import llm_writer
from enrichment.harvester import harvest_site
from sequencer import mailer, templates
from storage import store

bp = Blueprint("prospects", __name__)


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
    return Response("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Qwen controller gates | El Grande</title><style>
body{margin:0;background:#101512;color:#edf5f0;font:15px/1.55 system-ui,sans-serif}
header,main{max-width:1100px;margin:auto;padding:22px}header{background:#164c48}
a{color:#71ddd0}section,.draft{background:#1a2521;border:1px solid #33463f;
border-radius:12px;padding:18px;margin:16px 0}h1,h2,h3{line-height:1.2}
.muted{color:#bed0c7;font-size:13px}.email{background:#fff;color:#111;
border-radius:8px;padding:18px;margin:12px 0;max-width:650px}
.email p{white-space:pre-wrap;margin:0 0 14px}.pass{color:#78e0a7}
.status{font-weight:700}
</style><header><h1>Qwen controller gates</h1>
<p>The controller assesses source facts and service fit, then fills a fixed template with the
greeting, sender introduction, All By DeVoll service summary, research transition, contact invitation,
closing thanks, signature, and inline logo. Qwen receives only the bounded packet and writes the
business-specific service-benefit paragraph. Each section must pass in order. A complete sequence enters the automatic send queue;
there is no per-message approval step. Sending still follows your mailbox setup, campaign switch,
daily cap, reply pause, and opt-out rules.</p>
<a href="/prospects">Back to Manistee County prospects</a></header><main>"""+cards+"""</main></html>""",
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
        ("all_three_identify_business_and_services", "All three identify All By DeVoll and its services"),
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



@bp.route("/api/prospects/test-proposal", methods=["POST"])
def test_proposal():
    """Send a controller-passed proposal based on one website to the fixed test inbox."""
    data = request.get_json(force=True, silent=True) or {}
    website = str(data.get("website") or "").strip()
    category = str(data.get("category") or "local business").strip()[:120]
    if not website.startswith(("https://", "http://")):
        return jsonify({"error": "Enter a website beginning with https:// or http://."}), 400
    if not TEST_SEND_ADDRESS:
        return jsonify({"error": "Set your test recipient or sending mailbox in Email outreach settings first."}), 400

    from urllib.parse import urlsplit
    from ipaddress import ip_address
    parsed = urlsplit(website)
    if not parsed.hostname or parsed.username or parsed.password:
        return jsonify({"error": "Enter a public business website URL."}), 400
    try:
        if not ip_address(parsed.hostname).is_global:
            return jsonify({"error": "The test website must use a public address."}), 400
    except ValueError:
        pass

    name = str(data.get("name") or parsed.hostname.removeprefix("www.")).strip()[:160]
    try:
        harvested = harvest_site("qwen-proposal-test", website)
        if not harvested.page_text:
            return jsonify({"error": "Could not read usable text from that website."}), 422
        lead = {"place_key": "qwen-proposal-test", "name": name,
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
        rendered = templates.render_email("test", 0, lead)
        if rendered is None:
            return jsonify({"error": "The saved sequence failed controller revalidation before delivery. Review the controller gates and retry."}), 422
        subject, body, html_body = rendered
        sent = mailer.send_email(TEST_SEND_ADDRESS, subject, body,
                                 dry_run=False, html_body=html_body)
        if sent.status != "sent":
            return jsonify({"error": sent.error or "SMTP did not send the test."}), 502
        return jsonify({"ok": True, "message": f"Proposal sent to test address {TEST_SEND_ADDRESS}.",
                        "subject": subject})
    except Exception as exc:
        return jsonify({"error": f"Proposal test failed ({type(exc).__name__}): {exc}"}), 502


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
<section id="proposal-test"><strong>Send yourself a website-based proposal test</strong>
<p class="hint">Enter a business website and type. The controller assesses the site, Qwen writes one gated proposal, and El Grande sends one email only to the configured test recipient.</p>
<label>Business website<input id="proposal-test-website" type="url" placeholder="https://example.com" required></label>
<label>Business type or category<input id="proposal-test-category" type="text" placeholder="Jewelry store, welder, construction company"></label>
<button id="proposal-test-send" onclick="sendProposalTest()">Generate and send one test proposal</button>
<p id="proposal-test-status" class="hint" aria-live="polite"></p></section>
<section><strong>Find more Manistee businesses</strong><p class="hint">Scan the public Chamber member directory in resumable batches of 100.
Use the button again to continue through later members.
El Grande keeps county ZIP matches eligible for outreach, flags other locations for review,
then visits public business websites to find published emails and prepare local Qwen sequences.
The scan does not send email; automatic sending remains governed by your Email outreach setting.</p>
<div class="actions"><button id="discover" onclick="discoverBusinesses()">Scan next Chamber batch and find emails</button>
<button id="prepare" onclick="prepareContacts()">Check and draft saved emails</button></div>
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
function prepareContacts(){return startJob('prepare','/api/prospects/prepare',
'Checking saved emails and preparing local Qwen drafts…')}
function discoverBusinesses(){return startJob('discover','/api/prospects/discover',
'Scanning Chamber listings, business websites and public emails…')}
function sendProposalTest(){const button=document.getElementById('proposal-test-send');
const status=document.getElementById('proposal-test-status');
const website=document.getElementById('proposal-test-website').value.trim();
const category=document.getElementById('proposal-test-category').value.trim();
if(!website){status.textContent='Enter the business website first.';return}
button.disabled=true;status.textContent='Reading the website and filling the controller email template…';
fetch('/api/prospects/test-proposal',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({website,category})}).then(async response=>{const result=await response.json();
status.textContent=response.ok?result.message:(result.error||'The test failed.');
}).catch(()=>{status.textContent='Could not reach the local outreach service.';})
.finally(()=>{button.disabled=false})}
</script></html>"""
