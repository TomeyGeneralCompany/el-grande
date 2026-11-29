"""The safety-critical tests. This software emails real people, so these
cover the guarantees that must never silently break:

  1. Nothing sends without BOTH keys of the gate.
  2. A dry run mutates nothing.
  3. Unwritten / unvalidated copy never reaches a recipient.
  4. Our own network failures don't burn a good lead.
  5. Suppressed and dead addresses are never contacted.

Offline: no network, no SMTP, temp DB only. Run: python tests/test_send_safety.py
"""
import hashlib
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

passed = 0


def check(name, cond, detail=""):
    global passed
    assert cond, f"FAILED: {name} {detail}"
    passed += 1
    print(f"  ok: {name}")


def emails_json(name="Baker Roofing"):
    source = "Baker Roofing provides residential roof repair and roof replacement."
    sections = {
        "greeting": f"Hello {name} team,",
        "thanks": "Thank you for taking the time to read this note.",
        "business_intro": ("All by Devoll offers low-cost cleanouts, scheduled trash pickup, "
                           "scrap metal collection, construction debris removal, and vehicle "
                           "service and maintenance."),
        "tailored_benefit": ("For roofing crews, scheduled trash pickup can give you a lower-cost "
                             "option to clear routine packaging and job-site waste."),
        "invitation": ("Contact us for more information, or reply with any questions about "
                       "service options."),
    }
    research = {
        "business_summary": source,
        "facts": [{"claim": "The company provides roof repair and replacement.",
                   "quote": source}],
        "service_matches": [{"service_id": "routine_trash",
                             "reason": "Roofing crews may have routine packaging and job-site waste."}],
        "source_digest": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "source_url": "https://example.test",
    }
    return json.dumps({
        "version": 2, "review_status": "pending", "business_research": research,
        "gate_checklist": {
            "evidence_quotes_verified": True,
            "all_three_emails_have_greeting": True,
            "all_three_emails_thank_reader": True,
            "all_three_identify_business_and_services": True,
            "all_three_have_researched_service_benefit": True,
            "all_three_invite_contact": True,
            "all_paragraphs_passed_sequential_gate": True,
        },
        "gates_passed": True,
        "steps": [{"subject": "a local service question",
                   "body": "\\n\\n".join(sections[key] for key in
                       ("thanks", "business_intro", "tailored_benefit", "invitation")),
                   "sections": sections, "service_id": "routine_trash"} for _ in range(3)],
    })


def save_approved_test_emails(conn, key, now):
    store.save_llm_emails(conn, key, emails_json(), now)
    store.set_email_review_status(conn, key, "approved", now)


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
save_approved_test_emails(conn, "k1", now)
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
save_approved_test_emails(conn2, "k1", now2)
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
save_approved_test_emails(conn3, "k1", now3)
store.add_suppression(conn3, "a@x.com", "unsubscribe_reply", now3)
row3 = store.due_sequences(conn3, now3)[0]
with patch("sequencer.mailer.smtplib.SMTP") as smtp:
    r = send_one_step(conn3, row3, dry_run=False, now=now3)
check("suppressed address is skipped", r == "skipped", r)
check("...and SMTP was never opened for it", not smtp.called)

# --------------------------------------- 6. rendering never leaks/breaks ----
from sequencer import templates                       # noqa: E402
subj, text, html = templates.render_email("dental", 0, {"llm_emails": emails_json(), "email_review_status": "approved"})
check("render uses the Qwen greeting and content without link placeholders",
      text.startswith("Hello Baker Roofing team,") and "[BOOK_LINK]" not in text)
check("footer carries an opt-out", "UNSUBSCRIBE" in text.upper())
check("no unfilled template braces", "{" not in html.split("<body")[1])
evil_data = json.loads(emails_json())
evil_data["steps"][0]["body"] += "\\n\\nNice <script>alert(1)</script> work in Dallas."
evil = json.dumps(evil_data)
_, _, ehtml = templates.render_email("dental", 0, {"llm_emails": evil, "email_review_status": "approved"})
check("injected markup is escaped in HTML",
      "<script>alert" not in ehtml and "&lt;script&gt;" in ehtml)
check("unreviewed Qwen preview cannot render into a sendable message",
      templates.render_email("dental", 0, {"llm_emails": emails_json(), "email_review_status": "pending"}) is None)
check("lead with no copy renders None (caller must skip)",
      templates.render_email("dental", 0, {}) is None)

for c, p in ((conn, path), (conn2, path2), (conn3, path3)):
    c.close()
    if os.path.exists(p):
        os.remove(p)

print(f"\nALL {passed} SEND-SAFETY CHECKS PASSED")
