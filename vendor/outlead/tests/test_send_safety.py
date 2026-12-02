"""The safety-critical tests. This software emails real people, so these
cover the guarantees that must never silently break:

  1. Nothing sends without BOTH keys of the gate.
  2. A dry run mutates nothing.
  3. Unwritten / unvalidated copy never reaches a recipient.
  4. Our own network failures don't burn a good lead.
  5. Suppressed and dead addresses are never contacted.

Offline: no network, no SMTP, temp DB only. Run: python tests/test_send_safety.py
"""
import json
import os
import smtplib
import socket
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.logbook import setup_logging          # noqa: E402
setup_logging("test-send-safety")
from enrichment import llm_writer               # noqa: E402

_contact_patch = patch.dict(llm_writer.OUTREACH_IDENTITY, {
    "phone": "(231) 555-0100",
    "email": "contact@allbydevoll.test",
    "website": "allbydevoll.com",
})
_contact_patch.start()

passed = 0


def check(name, cond, detail=""):
    global passed
    assert cond, f"FAILED: {name} {detail}"
    passed += 1
    print(f"  ok: {name}")


_SOURCE = ("Baker Roofing provides residential roof repair and roof replacement. "
           "The company serves homes throughout Manistee County and operates a local crew. "
           "Services include storm repair, roof inspections, shingle replacement, and gutters. "
           "The company works on historic homes and new construction projects. "
           "Business inquiries are handled through its website.")


def _source_text():
    return _SOURCE


def emails_json(name="Baker Roofing"):
    lead = {"place_key": "k1", "name": name, "category": "Roofer",
            "fit_reason": "Roofing contractor", "website": "http://x.com"}
    research = llm_writer._make_research(lead, _SOURCE)
    selected = research["service_matches"][:3]
    service_ids = [item["service_id"] for item in selected]
    services = [{"id": item["service_id"], "service_id": item["service_id"],
                 "description": llm_writer._service_catalog()[item["service_id"]],
                 "reason": item["reason"]} for item in selected]
    sections = {
        section: llm_writer._template_section(section, lead, services[0])
        for section in ("greeting", "business_intro", "research_intro", "invitation", "closing")
    }
    benefits = {
        "cleanouts": "Your roofing business could use cleanouts to help clear outdated materials or fixtures from a shop and free room for supplies between seasonal projects.",
        "routine_trash": "Your roofing business could use scheduled business trash pickup to simplify disposal of packaging and ordinary waste between roof replacement projects.",
        "scrap_metal": "Your roofing business could use scrap metal collection to keep cut metal flashing and other recyclable offcuts separate from ordinary job-site debris.",
        "construction_debris": "Your roofing business could use construction debris removal to help keep job sites clear while crews replace shingles and repair roofs.",
        "vehicle_maintenance": "Your roofing business could use vehicle maintenance to help keep work trucks ready to carry crews and materials between job sites.",
        "snow_removal": "Your roofing business could use snow plowing to help keep a business parking area and work access clear during winter weather.",
    }
    sections["tailored_benefit"] = " ".join(benefits[service_id]
                                               for service_id in service_ids)
    return json.dumps({
        "version": 5, "business_research": research,
        "gate_checklist": {
            "evidence_quotes_verified": True,
            "all_three_emails_have_greeting": True,
            "all_three_emails_have_closing_thanks": True,
            "all_three_identify_business_and_services": True,
            "all_three_have_researched_service_benefit": True,
            "all_three_invite_contact": True,
            "all_paragraphs_passed_sequential_gate": True,
        },
        "gates_passed": True,
        "steps": [{"subject": "a local service question",
                   "body": "\n\n".join(sections[key] for key in
                       llm_writer._ALLOWED_SECTIONS[1:]),
                   "sections": sections, "service_ids": service_ids}
                  for _ in range(3)],
    })

def save_gated_test_emails(conn, key, now):
    conn.execute("UPDATE leads SET website_text=?,fit_reason='Roofing contractor' WHERE place_key=?",
                 (_SOURCE, key))
    conn.commit()
    store.save_llm_emails(conn, key, emails_json(), now)


_db_counter = [0]


def fresh_db():
    """A throwaway DB per scenario. Unique filename each time — on Windows an
    open SQLite handle locks the file, so reusing one name fails."""
    from storage import store
    from core.models import Lead
    _db_counter[0] += 1
    path = os.path.join(tempfile.gettempdir(),
                        f"send_safety_test_{os.getpid()}_{_db_counter[0]}.db")
    if os.path.exists(path):
        os.remove(path)
    conn = store.connect(path)
    now = "2026-07-27T09:00:00"
    lead = Lead(place_key="k1", name="Baker Roofing", category="Roofer",
                address="a", phone="1", website="http://x.com", rating=4.8,
                reviews=62, maps_url="u", query="roofers in Dallas, TX")
    store.save_lead(conn, lead, now, vertical="commercial_contractor")
    store.save_enrichment(conn, "k1", "a@x.com", ["a@x.com"], "homepage",
                          "enriched", {}, [], "valid", now)
    store.enqueue_sequence(conn, "k1", "commercial_contractor", now)
    return conn, path, now


# ---------------------------------------------------- 1. the two-key gate ----
import config                                        # noqa: E402
from outreach import _resolve_dry_run, send_one_step  # noqa: E402
from storage import store                             # noqa: E402

with patch.dict(config.SEQUENCE, {"dry_run": True}):
    check("gate: dry_run=True refuses --live", _resolve_dry_run(True) == 2)
    check("gate: without --live it proceeds as a preview", _resolve_dry_run(False) == -1)

with patch.dict(config.SEQUENCE, {"dry_run": False}), \
     patch.object(config, "IDENTITY_IS_PLACEHOLDER", False), \
     patch("outreach.IDENTITY_IS_PLACEHOLDER", False):
    check("gate: both keys set -> allowed", _resolve_dry_run(True) == -1)

with patch.dict(config.SEQUENCE, {"dry_run": False}), \
     patch("outreach.IDENTITY_IS_PLACEHOLDER", True):
    check("gate: placeholder identity blocks live sending",
          _resolve_dry_run(True) == 2)

# ------------------------------------------- 2. dry run mutates nothing ----
conn, path, now = fresh_db()
save_gated_test_emails(conn, "k1", now)
before = conn.execute("SELECT current_step, status, next_send_at "
                      "FROM outreach_sequences WHERE place_key='k1'").fetchone()
row = store.due_sequences(conn, now)[0]
result = send_one_step(conn, row, dry_run=True, now=now)
after = conn.execute("SELECT current_step, status, next_send_at "
                     "FROM outreach_sequences WHERE place_key='k1'").fetchone()
check("dry run reports 'dry_run'", result == "dry_run", result)
check("dry run does NOT advance the step or change state",
      before == after, f"{before} -> {after}")
check("dry run leaves the lead still due", len(store.due_sequences(conn, now)) == 1)
conn.execute("UPDATE leads SET qualify_status='qualified',location_verified=1 WHERE place_key='k1'")
conn.execute("DELETE FROM outreach_sequences WHERE place_key='k1'")
conn.commit()
eligible = store.leads_ready_for_outreach(conn)
check("controller-passed sequence enters the automatic queue without approval",
      len(eligible) == 1 and eligible[0]["email_gate_status"] == "passed")
from storage.gate_store import save_website_text
save_website_text(conn, "k1", _SOURCE + " The company now offers appliance repair.")
check("changed website source revokes the previous controller pass",
      store.lead_row(conn, "k1")["email_gate_status"] == "blocked")
check("changed source returns the lead to the controller writing queue",
      len(store.leads_missing_emails_copy(conn)) == 1)

# ------------------------------- 3. no generated copy -> skip, don't send ----
conn2, path2, now2 = fresh_db()          # no llm_emails saved
row2 = store.due_sequences(conn2, now2)[0]
with patch("sequencer.mailer.smtplib.SMTP") as smtp:
    r = send_one_step(conn2, row2, dry_run=False, now=now2)
check("lead with no written emails is skipped", r == "skipped", r)
check("...and SMTP was never even opened", not smtp.called)
check("...and the sequence stays active for a later backfill",
      conn2.execute("SELECT status FROM outreach_sequences WHERE place_key='k1'"
                    ).fetchone()[0] == "active")

# --------------------------- 4. our network failure must not burn a lead ----
save_gated_test_emails(conn2, "k1", now2)
row2 = store.due_sequences(conn2, now2)[0]
with patch("sequencer.mailer.smtplib.SMTP",
           side_effect=socket.gaierror(11001, "getaddrinfo failed")), \
     patch("sequencer.mailer._credentials", return_value=("me@x.com", "pw")), \
     patch("sequencer.mailer.time.sleep"):
    r = send_one_step(conn2, row2, dry_run=False, now=now2)
check("DNS/network failure returns 'retry_later'", r == "retry_later", r)
check("...and the lead stays active (not burned)",
      conn2.execute("SELECT status FROM outreach_sequences WHERE place_key='k1'"
                    ).fetchone()[0] == "active")
check("...and it's still in the due list", len(store.due_sequences(conn2, now2)) == 1)

# a genuinely refused address SHOULD stop the sequence
row2 = store.due_sequences(conn2, now2)[0]
with patch("sequencer.mailer.smtplib.SMTP",
           side_effect=smtplib.SMTPRecipientsRefused({"a@x.com": (550, b"no such user")})), \
     patch("sequencer.mailer._credentials", return_value=("me@x.com", "pw")):
    r = send_one_step(conn2, row2, dry_run=False, now=now2)
check("refused address returns 'failed'", r == "failed", r)
check("...and the sequence is stopped",
      conn2.execute("SELECT status FROM outreach_sequences WHERE place_key='k1'"
                    ).fetchone()[0] == "stopped")

# ------------------------------------- 5. suppression is always enforced ----
conn3, path3, now3 = fresh_db()
save_gated_test_emails(conn3, "k1", now3)
store.add_suppression(conn3, "a@x.com", "unsubscribe_reply", now3)
row3 = store.due_sequences(conn3, now3)[0]
with patch("sequencer.mailer.smtplib.SMTP") as smtp:
    r = send_one_step(conn3, row3, dry_run=False, now=now3)
check("suppressed address is skipped", r == "skipped", r)
check("...and SMTP was never opened for it", not smtp.called)

# --------------------------------------- 6. rendering never leaks/breaks ----
from sequencer import templates                       # noqa: E402
render_lead = {"llm_emails": emails_json(), "email_gate_status": "passed",
               "website_text": _source_text(), "name": "Baker Roofing",
               "category": "Roofer", "fit_reason": "Roofing contractor",
               "website": "http://x.com"}
subj, text, html = templates.render_email("dental", 0, render_lead)
check("render uses the fixed greeting and content without link placeholders",
      text.startswith("Hello Baker Roofing team,") and "[BOOK_LINK]" not in text)
check("template includes configured phone, email, and website",
      "(231) 555-0100" in text and "contact@allbydevoll.test" in text
      and "https://allbydevoll.com" in text)
check("contact details are clickable in HTML",
      'href="tel:2315550100"' in html
      and 'href="mailto:contact@allbydevoll.test"' in html
      and 'href="https://allbydevoll.com"' in html)
check("footer carries an opt-out", "UNSUBSCRIBE" in text.upper())
check("no unfilled template braces", "{" not in html.split("<body")[1])
evil_data = json.loads(emails_json())
evil_data["steps"][0]["sections"]["tailored_benefit"] += " <script>alert(x)</script>"
evil_data["steps"][0]["body"] = "\n\n".join(
    evil_data["steps"][0]["sections"][key] for key in
    llm_writer._ALLOWED_SECTIONS[1:])
evil = json.dumps(evil_data)
_, _, ehtml = templates.render_email("dental", 0, {**render_lead, "llm_emails": evil})
check("injected markup is escaped in HTML",
      "<script>alert" not in ehtml and "&lt;script&gt;" in ehtml)
check("a controller-passed sequence renders without a human approval flag",
      templates.render_email("dental", 0, render_lead) is not None)
check("lead with no copy renders None (caller must skip)",
      templates.render_email("dental", 0, {}) is None)

for c, p in ((conn, path), (conn2, path2), (conn3, path3)):
    c.close()
    if os.path.exists(p):
        os.remove(p)

_contact_patch.stop()
print(f"\nALL {passed} SEND-SAFETY CHECKS PASSED")
