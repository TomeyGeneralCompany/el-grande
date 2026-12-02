"""
The lead store. Now three tables:

  leads  — the durable record. `place_key` PRIMARY KEY = automatic dedupe.
           `status` tracks pipeline stage (extracted -> enriched later).
  queue  — the crash-resume work list. Collection enqueues listings as
           'pending'; extraction flips each to 'done' (or 'failed'). A run that
           dies mid-way leaves 'pending' rows, so restarting continues exactly
           where it stopped instead of re-scraping from zero.
  run_log — one row per run (when, query, how many). Powers rate discipline:
           the daily cap and the between-run cooldown.

Plus CSV export of a run's leads (Excel-friendly, contact fields first).
"""

import csv
import json
import re
import sqlite3
from dataclasses import asdict
from datetime import datetime

from config import DB_PATH, EXPORTS_DIR, SEQUENCE
from core.logbook import get_logger
from core.models import Listing

log = get_logger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    place_key   TEXT PRIMARY KEY,
    name TEXT, category TEXT, address TEXT, phone TEXT, website TEXT,
    rating REAL, reviews INTEGER, maps_url TEXT, query TEXT,
    status TEXT DEFAULT 'extracted', first_seen TEXT, last_seen TEXT
);
CREATE TABLE IF NOT EXISTS queue (
    query TEXT, place_key TEXT, name TEXT, url TEXT,
    status TEXT DEFAULT 'pending',   -- pending | done | failed
    enqueued_at TEXT,
    PRIMARY KEY (query, place_key)
);
CREATE TABLE IF NOT EXISTS run_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query TEXT, started_at TEXT, ended_at TEXT,
    extracted INTEGER, outcome TEXT
);
CREATE TABLE IF NOT EXISTS suppressions (
    email TEXT PRIMARY KEY,
    reason TEXT,          -- unsubscribe_reply | bounced | manual
    added_at TEXT
);
CREATE TABLE IF NOT EXISTS outreach_sequences (
    place_key TEXT PRIMARY KEY,
    service_fit TEXT,                     -- which template track
    current_step INTEGER DEFAULT 0,       -- 0 = not started yet
    status TEXT DEFAULT 'active',         -- active | replied | stopped | completed
    stop_reason TEXT,                     -- unsubscribed | replied | bounced | suppressed
    next_send_at TEXT,
    started_at TEXT,                      -- when enqueued
    first_sent_at TEXT,                   -- when step 0 actually sent (anchors delays)
    last_sent_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS outreach_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_key TEXT, step INTEGER, email TEXT, subject TEXT,
    sent_at TEXT, status TEXT, dry_run INTEGER DEFAULT 0, error TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT          -- JSON-encoded; reads fall back to config defaults
);
CREATE TABLE IF NOT EXISTS discovery_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    query TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    found_count INTEGER DEFAULT 0,
    new_count INTEGER DEFAULT 0,
    merged_count INTEGER DEFAULT 0,
    with_website_count INTEGER DEFAULT 0,
    outcome TEXT NOT NULL DEFAULT 'ok',
    detail TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS call_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_key TEXT NOT NULL,
    business_name TEXT DEFAULT '',
    to_number TEXT NOT NULL,
    from_number TEXT NOT NULL,
    agent_number TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'prospect_first',
    provider TEXT NOT NULL DEFAULT 'twilio',
    call_sid TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued',
    disposition TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    duration_s INTEGER DEFAULT 0,
    callback_at TEXT DEFAULT '',
    started_at TEXT NOT NULL,
    ended_at TEXT DEFAULT '',
    error TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS call_suppressions (
    phone_norm TEXT PRIMARY KEY,
    place_key TEXT DEFAULT '',
    reason TEXT NOT NULL,
    added_at TEXT NOT NULL
);
"""

_SOCIAL_COLS = ["facebook", "instagram", "linkedin", "youtube", "tiktok", "twitter"]

_PLACE_COLS = ["open_state", "hours", "price_level", "plus_code"]

_QUALIFY_COLS = ["quality_score", "service_fit", "fit_reason", "qualify_status"]

_CSV_COLUMNS = (["name", "category", "phone", "website_phones", "website",
                 "email", "email_status", "all_emails"]
                + _SOCIAL_COLS
                + ["address", "rating", "reviews", "reviews_text",
                   "open_state", "hours", "price_level", "plus_code"]
                + _QUALIFY_COLS
                + ["query", "maps_url"])

# Columns added after the leads table first shipped. Applied via additive
# migration so existing databases upgrade without losing any data.
#   M5: email, all_emails, email_source
#   M7: social profile links
#   M8: website_phones
#   M9: open_state, hours, price_level, plus_code
#   M11: email_status (valid | risky | invalid | unknown)
#   Phase 2 stage 1: quality_score, service_fit, fit_reason, qualify_status
#   Phase 2 GTM: vertical (scrape-time business vertical -> email routing key)
_MIGRATIONS = ([
    ("email", "TEXT"),
    ("all_emails", "TEXT"),
    ("email_source", "TEXT"),
] + [(col, "TEXT") for col in _SOCIAL_COLS]
  + [("website_phones", "TEXT")]
  + [(col, "TEXT") for col in _PLACE_COLS]
  + [("email_status", "TEXT")]
  + [("quality_score", "INTEGER"), ("service_fit", "TEXT"),
     ("fit_reason", "TEXT"), ("qualify_status", "TEXT")]
  + [("vertical", "TEXT")]
  + [("personal_line", "TEXT")]    # legacy (superseded by llm_emails)
  + [("llm_emails", "TEXT")]       # JSON: gated Qwen draft, research, and sections
  + [("business_research_json", "TEXT")]
  + [("business_research_at", "TEXT")]
  + [("email_gate_status", "TEXT")]  # passed | blocked; passed sequences may auto-send
  + [("reviews_text", "TEXT")]     # JSON: captured Google reviews (opt-in group)
  # Homepage text, kept so the gate can check accreditations and out-of-hours
  # claims without going back to the network. That's what makes a gate re-run
  # on stored leads instant and free.
  + [("website_text", "TEXT")]
  # Gate results. `door` is the one to read: 1 means a customer said they have
  # the problem, 2 means only their setup suggests it — measured separately or
  # you can never tell which half of the funnel is working.
  + [("gate_status", "TEXT"), ("drop_reason", "TEXT"), ("door", "INTEGER"),
     ("tier", "TEXT"), ("priority_score", "INTEGER"),
     ("problem_type", "TEXT"), ("problem_summary", "TEXT"),
     ("gap", "TEXT"), ("offer", "TEXT"),
     ("evidence_count", "INTEGER"),
     ("quality_ratio", "REAL"), ("praise_point", "TEXT"),
     ("quotes", "TEXT"),          # JSON: the 1-2 quotes with date + stars
     ("judge_verdict", "TEXT"),   # JSON: cached LLM verdict, so re-runs are free
     ("gated_at", "TEXT"),
     ("discovery_source", "TEXT"), ("discovery_url", "TEXT"),
     ("discovered_at", "TEXT"), ("location_verified", "INTEGER"),
     ("last_called_at", "TEXT"), ("last_call_disposition", "TEXT"),
     ("call_count", "INTEGER"), ("call_notes", "TEXT"),
     ("callback_at", "TEXT"), ("do_not_call", "INTEGER")])


# Field groups the operator can switch on/off per run. Maps-side groups are
# "free" (one page load); enrichment groups cost a website visit each.
FIELD_GROUPS = {
    "basics":         ["name", "category", "address"],
    "phone_website":  ["phone", "website"],
    "ratings":        ["rating", "reviews"],
    "hours_price":    ["open_state", "hours", "price_level", "plus_code"],
    "emails":         ["email", "email_status", "all_emails"],
    "socials":        _SOCIAL_COLS,
    "website_phones": ["website_phones"],
    "reviews_text":   ["reviews_text"],
}
ENRICH_GROUPS = {"emails", "socials", "website_phones"}   # need a website visit


def groups_from_arg(spec: str | None) -> list[str]:
    """Parse a --fields "a,b,c" spec into valid group keys; default = all."""
    if not spec:
        return list(FIELD_GROUPS)
    picked = [g.strip() for g in spec.split(",") if g.strip() in FIELD_GROUPS]
    if "basics" not in picked:
        picked.insert(0, "basics")            # name/category/address always kept
    return picked or list(FIELD_GROUPS)


def columns_for_groups(groups) -> list[str]:
    """CSV columns for the chosen groups, in the canonical order."""
    wanted = {"name"}
    for g in groups:
        wanted |= set(FIELD_GROUPS.get(g, []))
    cols = [c for c in _CSV_COLUMNS if c in wanted]
    for extra in ("query", "maps_url"):        # always keep for traceability
        if extra not in cols:
            cols.append(extra)
    return cols


def wants_enrichment(groups) -> bool:
    return bool(set(groups) & ENRICH_GROUPS)


def connect(path=None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or DB_PATH))
    conn.executescript(_SCHEMA)
    conn.commit()
    migrate(conn)
    return conn


def migrate(conn) -> None:
    """Add any newer columns to an existing leads table. Safe to run every
    time — only missing columns are added; existing data is untouched."""
    have = {row[1] for row in conn.execute("PRAGMA table_info(leads)")}
    for column, coltype in _MIGRATIONS:
        if column not in have:
            conn.execute(f"ALTER TABLE leads ADD COLUMN {column} {coltype}")
            log.debug("migration: added leads.%s", column)
    # Existing v2 previews used model-generated research and required human
    # approval. They are not eligible for the new deterministic release gate;
    # the normal backfill regenerates them under the current rules.
    conn.execute("UPDATE leads SET email_gate_status='blocked' "
                 "WHERE llm_emails IS NOT NULL AND email_gate_status IS NULL")
    conn.commit()


def seed_contact_file(conn, filename: str, source_key: str) -> int:
    """Import one bundled CSV once, preserving edits to contacts already present."""
    import re
    from pathlib import Path

    marker = f"seed:{source_key}"
    if conn.execute("SELECT 1 FROM settings WHERE key = ?", (marker,)).fetchone():
        return 0
    inserted = 0
    with Path(filename).open(newline="", encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            name = (row.get("name") or "").strip()
            if not name:
                continue
            key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            place_key = f"manistee-initial:{key}"
            now = datetime.now().astimezone().isoformat(timespec="seconds")
            cur = conn.execute(
                """INSERT OR IGNORE INTO leads
                   (place_key,name,category,address,phone,website,email,email_status,
                    query,vertical,fit_reason,website_text,status,first_seen,last_seen)
                   VALUES (?,?,?,?,?,?,?,'unknown',?,'local',?,?, 'extracted',?,?)""",
                (place_key, name, row.get("category") or "Local prospect",
                 row.get("address") or "", row.get("phone") or "",
                 row.get("website") or "", row.get("email") or "",
                 "Manistee County initial contacts",
                 row.get("work_to_pitch") or "",
                 "Publicly listed contact details from the initial list. "
                 "Potential service fit noted in that list: "
                 + (row.get("work_to_pitch") or "not specified"),
                 now, now),
            )
            inserted += cur.rowcount
    conn.execute("INSERT INTO settings(key,value) VALUES(?,?)",
                 (marker, json.dumps({"inserted": inserted})))
    conn.commit()
    return inserted


def initial_contacts(conn) -> list[dict]:
    """Return bundled and directory-discovered Manistee contacts."""
    cur = conn.execute(
        """SELECT place_key,name,category,address,phone,email,email_status,fit_reason,
                  website,discovery_source,discovery_url,location_verified
           FROM leads
           WHERE place_key LIKE 'manistee-initial:%' OR discovery_source IS NOT NULL
           ORDER BY name""")
    cols = [column[0] for column in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


_GENERIC_WEBSITE_HOSTS = frozenset({
    "facebook.com", "m.facebook.com", "instagram.com", "linkedin.com",
    "yelp.com", "google.com", "maps.google.com", "linktr.ee", "twitter.com",
    "x.com", "tiktok.com", "youtube.com", "yellowpages.com", "bbb.org",
})


def _norm_business_name(value: str | None) -> str:
    import unicodedata
    folded = unicodedata.normalize("NFKD", str(value or "")).encode(
        "ascii", "ignore"
    ).decode().lower()
    return re.sub(r"[^a-z0-9]+", "", folded)


def _norm_website_host(url: str | None) -> str:
    from urllib.parse import urlsplit
    raw = str(url or "").strip()
    if not raw:
        return ""
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw
    try:
        host = (urlsplit(raw).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""
    if not host or host in _GENERIC_WEBSITE_HOSTS or any(
        host.endswith("." + generic) for generic in _GENERIC_WEBSITE_HOSTS
    ):
        return ""
    return host


def _norm_phone(value: str | None) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits if len(digits) >= 10 else ""


def find_existing_lead(conn, *, place_key: str = "", name: str = "",
                       phone: str = "", website: str = "") -> str | None:
    """Cross-source deduplication across Chamber, Google listings, and CSVs.

    Matches an existing lead by exact place_key, normalized company website
    domain, normalized business name, or 10-digit phone number so a business
    is never duplicated or contacted twice across sources.
    """
    if place_key:
        exact = conn.execute(
            "SELECT place_key FROM leads WHERE place_key = ?", (place_key,)
        ).fetchone()
        if exact:
            return exact[0]

    target_host = _norm_website_host(website)
    target_name = _norm_business_name(name)
    target_phone = _norm_phone(phone)
    if not (target_host or target_name or target_phone):
        return None

    rows = conn.execute(
        "SELECT place_key, name, phone, website FROM leads"
    ).fetchall()
    if target_host:
        for row_pk, _rname, _rphone, rweb in rows:
            if rweb and _norm_website_host(rweb) == target_host:
                return row_pk
    if target_name:
        for row_pk, rname, _rphone, _rweb in rows:
            if rname and _norm_business_name(rname) == target_name:
                return row_pk
    if target_phone:
        for row_pk, _rname, rphone, _rweb in rows:
            if rphone and _norm_phone(rphone) == target_phone:
                return row_pk
    return None


def record_directory_lead(conn, item: dict, source: str, now: str,
                          location_verified: bool,
                          *, query_label: str = "Manistee public directory",
                          place_key_prefix: str = "manistee-directory") -> tuple[str, bool]:
    """Persist one discovered business (Chamber or Google) and merge duplicates."""
    import hashlib

    name = (item.get("name") or "").strip()
    if not name:
        return "", False
    website = (item.get("website") or "").strip()
    if website and not website.lower().startswith(("http://", "https://")):
        website = "https://" + website
    phone = (item.get("phone") or "").strip()
    explicit_key = (item.get("place_key") or "").strip()

    existing_key = find_existing_lead(
        conn, place_key=explicit_key, name=name, phone=phone, website=website
    )
    if existing_key:
        trusted_location = location_verified or existing_key.startswith("manistee-initial:")
        conn.execute(
            """UPDATE leads SET
                 category=COALESCE(NULLIF(category,''), ?),
                 address=COALESCE(NULLIF(address,''), ?),
                 phone=COALESCE(NULLIF(phone,''), ?),
                 website=COALESCE(NULLIF(website,''), ?),
                 rating=COALESCE(rating, ?),
                 reviews=COALESCE(reviews, ?),
                 maps_url=COALESCE(NULLIF(maps_url,''), ?),
                 discovery_source=COALESCE(NULLIF(discovery_source,''), ?),
                 discovery_url=COALESCE(NULLIF(discovery_url,''), ?),
                 discovered_at=COALESCE(NULLIF(discovered_at,''), ?),
                 location_verified=MAX(COALESCE(location_verified,0),?),
                 last_seen=?
               WHERE place_key=?""",
            (item.get("category"), item.get("address"), phone or None,
             website or None, item.get("rating"), item.get("reviews"),
             item.get("maps_url") or "", source, item.get("source_url") or "",
             now, int(trusted_location), now, existing_key),
        )
        conn.commit()
        return existing_key, False

    if explicit_key:
        place_key = explicit_key
    else:
        name_key = _norm_business_name(name)
        addr_key = _norm_business_name(item.get("address"))
        phone_key = _norm_phone(phone)
        signature = "|".join((name_key, addr_key, phone_key))
        suffix = hashlib.sha256(signature.encode()).hexdigest()[:20]
        place_key = f"{place_key_prefix}:{suffix}"

    conn.execute(
        """INSERT OR IGNORE INTO leads
           (place_key,name,category,address,phone,website,rating,reviews,maps_url,
            query,vertical,status,first_seen,last_seen,discovery_source,
            discovery_url,discovered_at,location_verified)
           VALUES (?,?,?,?,?,?,?,?,?,?, 'local',
                   'extracted',?,?,?,?,?,?)""",
        (place_key, name, item.get("category"), item.get("address"),
         phone or None, website or None, item.get("rating"), item.get("reviews"),
         item.get("maps_url") or "", query_label, now, now, source,
         item.get("source_url") or "", now, int(location_verified)),
    )
    conn.commit()
    return place_key, conn.execute(
        "SELECT changes()"
    ).fetchone()[0] == 1



def import_prospects_csv(conn, csv_text: str, source_label: str = "CSV import",
                         now: str = "") -> dict:
    """Import operator-supplied prospect rows from CSV text into local SQLite."""
    import csv
    import hashlib
    import io
    from datetime import datetime, timezone

    if not now:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError("CSV must include a header row (e.g. name, website, email, phone, category, address).")

    def pick(row: dict, *keys: str) -> str:
        lowered = {str(k or "").strip().lower().replace(" ", "_"): str(v or "").strip()
                   for k, v in row.items()}
        for k in keys:
            if lowered.get(k):
                return lowered[k]
        return ""

    inserted = updated = skipped = 0
    for idx, raw_row in enumerate(reader):
        if idx >= 2000:
            break
        name = pick(raw_row, "name", "business_name", "business", "company")[:180]
        if not name:
            skipped += 1
            continue
        website = pick(raw_row, "website", "url", "site")[:300]
        if website and not website.lower().startswith(("http://", "https://")):
            website = "https://" + website
        email = pick(raw_row, "email", "public_email", "contact_email")[:254]
        phone = pick(raw_row, "phone", "phone_number", "tel")[:40]
        category = pick(raw_row, "category", "type", "industry")[:120] or "Local business"
        address = pick(raw_row, "address", "city", "location", "area")[:240]
        notes = pick(raw_row, "notes", "fit_reason", "work_to_pitch", "description")[:500]
        sig = "|".join((name.lower(), website.lower(), email.lower()))
        place_key = "csv-import:" + hashlib.sha256(sig.encode("utf-8")).hexdigest()[:20]
        matched_key = find_existing_lead(
            conn, place_key=place_key, name=name, phone=phone, website=website
        )
        if matched_key:
            conn.execute(
                """UPDATE leads SET
                     category=COALESCE(NULLIF(?,''), category),
                     address=COALESCE(NULLIF(?,''), address),
                     phone=COALESCE(NULLIF(?,''), phone),
                     website=COALESCE(NULLIF(?,''), website),
                     email=COALESCE(NULLIF(?,''), email),
                     fit_reason=COALESCE(NULLIF(?,''), fit_reason),
                     discovery_source=COALESCE(NULLIF(discovery_source,''), ?),
                     location_verified=1, last_seen=?
                   WHERE place_key=?""",
                (category, address, phone, website, email, notes, source_label, now, matched_key),
            )
            updated += 1
        else:
            conn.execute(
                """INSERT INTO leads
                   (place_key,name,category,address,phone,website,email,email_status,
                    maps_url,query,vertical,fit_reason,status,first_seen,last_seen,
                    discovery_source,location_verified)
                   VALUES (?,?,?,?,?,?,?,'unknown','',?, 'local',?,'extracted',?,?,?,1)""",
                (place_key, name, category, address, phone, website, email,
                 source_label, notes, now, now, source_label),
            )
            inserted += 1
    conn.commit()
    return {"inserted": inserted, "updated": updated, "skipped": skipped}


def set_manual_email_status(conn, place_key: str, status: str, now: str) -> None:
    """Save the syntax-and-MX result for a user-supplied email address."""
    conn.execute(
        "UPDATE leads SET email_status=?, status='enriched', last_seen=? WHERE place_key=?",
        (status, now, place_key))
    conn.commit()


# --------------------------------------------------------------- leads ----

def save_lead(conn, lead, now: str, vertical=None) -> bool:
    """Insert a lead or refresh last_seen. Returns True if it was NEW.

    `vertical`, when given, tags the lead with the scrape's business vertical
    (e.g. 'insurance', 'dental') — the routing key that later decides WHICH
    email track this lead gets, and which spreadsheet tab it lands in.

    Set ONCE, on the run that first found the business. It used to be last
    write wins, which quietly re-tagged leads: a Manchester plumber turned up
    again in an "emergency electrician" search, and the re-save moved it into
    the electrician vertical — where it would have been pitched the wrong
    product. `query` already behaves this way, and the two describe the same
    event, so they now agree. Re-target deliberately with retag_vertical()."""
    d = asdict(lead)
    # reviews_text is a list of dicts on the dataclass; SQLite takes JSON.
    reviews_json = json.dumps(d.get("reviews_text")) if d.get("reviews_text") else None
    existing_key = find_existing_lead(
        conn,
        place_key=lead.place_key,
        name=d.get("name") or "",
        phone=d.get("phone") or "",
        website=d.get("website") or "",
    )
    exists = existing_key is not None
    if exists:
        target_key = existing_key
        conn.execute(
            """UPDATE leads SET
                 last_seen = ?,
                 vertical = COALESCE(NULLIF(vertical, ''), ?),
                 category = COALESCE(NULLIF(category, ''), ?),
                 address = COALESCE(NULLIF(address, ''), ?),
                 phone = COALESCE(NULLIF(phone, ''), ?),
                 website = COALESCE(NULLIF(website, ''), ?),
                 rating = COALESCE(rating, ?),
                 reviews = COALESCE(reviews, ?),
                 maps_url = COALESCE(NULLIF(maps_url, ''), ?),
                 discovery_source = COALESCE(NULLIF(discovery_source, ''), 'Google Maps'),
                 discovered_at = COALESCE(NULLIF(discovered_at, ''), ?)
               WHERE place_key = ?""",
            (now, vertical or "", d.get("category"), d.get("address"),
             d.get("phone"), d.get("website"), d.get("rating"), d.get("reviews"),
             d.get("maps_url"), now, target_key),
        )
        # Re-scrapes can newly carry reviews (the group may have been off the
        # first time). Only overwrite when we actually captured some.
        if reviews_json:
            conn.execute("UPDATE leads SET reviews_text = ? WHERE place_key = ?",
                         (reviews_json, target_key))
        log.debug("dedupe: %r already stored as %s, refreshed last_seen", lead.name, target_key)
    else:
        conn.execute(
            """INSERT INTO leads (place_key, name, category, address, phone,
                   website, rating, reviews, maps_url, query, vertical,
                   open_state, hours, price_level, plus_code, reviews_text,
                   status, first_seen, last_seen, discovery_source,
                   discovery_url, discovered_at, location_verified)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                       'extracted', ?, ?, 'Google Maps', ?, ?, 1)""",
            (d["place_key"], d["name"], d["category"], d["address"], d["phone"],
             d["website"], d["rating"], d["reviews"], d["maps_url"], d["query"],
             vertical, d["open_state"], d["hours"], d["price_level"],
             d["plus_code"], reviews_json, now, now, d.get("maps_url") or "", now),
        )
    conn.commit()
    return not exists


# ------------------------------------------------ email enrichment ----

def leads_needing_email(conn, query=None, limit=None, discovery_source=None) -> list:
    """Leads that have a website but haven't been through enrichment yet.
    Returns (place_key, name, website) tuples. This IS the resume list —
    already-enriched leads are excluded, so a re-run only does what's left."""
    sql = ("SELECT place_key, name, website, category, query, rating, reviews, "
           "reviews_text, fit_reason, address FROM leads WHERE website IS NOT NULL AND website != '' "
           "AND status = 'extracted'")
    params = []
    if query:
        sql += " AND query = ?"
        params.append(query)
    if discovery_source:
        sql += " AND discovery_source = ?"
        params.append(discovery_source)
    sql += " ORDER BY reviews DESC"   # richest businesses first
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    return conn.execute(sql, params).fetchall()


def save_enrichment(conn, place_key, email, all_emails, source, status,
                    socials, phones, email_status, now) -> None:
    """Record an enrichment result (email + verdict + socials + phones)."""
    socials = socials or {}
    conn.execute(
        """UPDATE leads SET email = ?, email_status = ?, all_emails = ?,
               email_source = ?, status = ?, facebook = ?, instagram = ?,
               linkedin = ?, youtube = ?, tiktok = ?, twitter = ?,
               website_phones = ?, last_seen = ? WHERE place_key = ?""",
        (email, email_status, ", ".join(all_emails) if all_emails else None,
         source, status, socials.get("facebook"), socials.get("instagram"),
         socials.get("linkedin"), socials.get("youtube"),
         socials.get("tiktok"), socials.get("twitter"),
         ", ".join(phones) if phones else None, now, place_key),
    )
    conn.commit()


def save_llm_emails(conn, place_key, emails_json, now) -> None:
    """Store a sequence only after the deterministic controller revalidates it."""
    try:
        payload = json.loads(emails_json)
    except (TypeError, json.JSONDecodeError):
        raise ValueError("Refusing to store non-JSON generated email")
    lead = lead_row(conn, place_key)
    if not lead:
        raise ValueError("Refusing to store an email for an unknown prospect")
    from enrichment.llm_writer import validate_saved_draft
    if not validate_saved_draft(lead, payload, lead.get("website_text") or ""):
        raise ValueError("Refusing to store an email that did not pass all gates")
    research = payload.get("business_research") or {}
    conn.execute(
        """UPDATE leads SET llm_emails = ?, business_research_json = ?,
               business_research_at = ?, email_gate_status = 'passed',
               last_seen = ? WHERE place_key = ?""",
        (emails_json, json.dumps(research, ensure_ascii=False), now, now, place_key),
    )
    conn.commit()


def leads_missing_emails_copy(conn) -> list:
    """Verified-email leads missing a current controller-passed sequence.
    Returns
    (place_key, name, category, query, rating, reviews, website) dicts."""
    cur = conn.execute(
        """SELECT place_key, name, category, query, rating, reviews, website,
                  reviews_text
           FROM leads
           WHERE email IS NOT NULL AND email != '' AND email_status = 'valid'
             AND COALESCE(email_gate_status, 'blocked') != 'passed'
             AND website IS NOT NULL AND website != ''""")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def leads_needing_autoprepare(conn, *, limit: int = 3,
                              retry_cutoff_iso: str = "") -> list[dict]:
    """Prospects with a website that still need verification, qualification,
    or a controller-approved Qwen draft before automatic outreach can send.

    Fresh leads (never attempted) always run ahead of earlier draft failures,
    and failed drafts wait until `retry_cutoff_iso` so one broken site never
    blocks the queue.
    """
    sql = """
        SELECT l.* FROM leads l
        LEFT JOIN outreach_sequences s ON s.place_key = l.place_key
        LEFT JOIN suppressions sup
               ON l.email IS NOT NULL AND l.email != ''
              AND sup.email = LOWER(l.email)
        WHERE l.website IS NOT NULL AND l.website != ''
          AND COALESCE(l.email_gate_status, 'blocked') != 'passed'
          AND COALESCE(l.status, 'extracted') NOT IN ('site_dead', 'no_email')
          AND COALESCE(l.email_status, '') != 'invalid'
          AND COALESCE(l.qualify_status, '') != 'skip'
          AND COALESCE(l.location_verified, 1) = 1
          AND s.place_key IS NULL
          AND sup.email IS NULL
          AND (
              COALESCE(l.email_gate_status, '') != 'draft_failed'
              OR l.business_research_at IS NULL
              OR l.business_research_at <= ?
          )
        ORDER BY
            CASE WHEN l.business_research_at IS NULL THEN 0 ELSE 1 END ASC,
            COALESCE(l.business_research_at, '') ASC,
            COALESCE(l.reviews, 0) DESC,
            COALESCE(l.first_seen, '') ASC
        LIMIT ?
    """
    cur = conn.execute(sql, (retry_cutoff_iso, max(1, int(limit))))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def save_site_contacts(conn, place_key: str, socials: dict | None,
                       phones: list[str] | None, now: str) -> None:
    """Fill in discovered socials/phones without overwriting an existing email."""
    socials = socials or {}
    phone_text = ", ".join(phones) if phones else None
    conn.execute(
        """UPDATE leads SET
               facebook = COALESCE(NULLIF(facebook, ''), ?),
               instagram = COALESCE(NULLIF(instagram, ''), ?),
               linkedin = COALESCE(NULLIF(linkedin, ''), ?),
               youtube = COALESCE(NULLIF(youtube, ''), ?),
               tiktok = COALESCE(NULLIF(tiktok, ''), ?),
               twitter = COALESCE(NULLIF(twitter, ''), ?),
               website_phones = COALESCE(NULLIF(website_phones, ''), ?),
               last_seen = ?
           WHERE place_key = ?""",
        (socials.get("facebook"), socials.get("instagram"),
         socials.get("linkedin"), socials.get("youtube"),
         socials.get("tiktok"), socials.get("twitter"),
         phone_text, now, place_key),
    )
    conn.commit()


def mark_draft_failed(conn, place_key: str, now: str) -> None:
    """Record a draft failure timestamp so the autopilot rotates to fresh leads."""
    conn.execute(
        """UPDATE leads SET email_gate_status = 'draft_failed',
               business_research_at = ?, last_seen = ?
           WHERE place_key = ?""",
        (now, now, place_key),
    )
    conn.commit()


def count_pending_autoprepare(conn, *, retry_cutoff_iso: str = "") -> int:
    """Count compiled prospects with websites still waiting to be scanned/drafted."""
    row = conn.execute(
        """SELECT COUNT(*) FROM leads l
           LEFT JOIN outreach_sequences s ON s.place_key = l.place_key
           LEFT JOIN suppressions sup
                  ON l.email IS NOT NULL AND l.email != ''
                 AND sup.email = LOWER(l.email)
           WHERE l.website IS NOT NULL AND l.website != ''
             AND COALESCE(l.email_gate_status, 'blocked') != 'passed'
             AND COALESCE(l.status, 'extracted') NOT IN ('site_dead', 'no_email')
             AND COALESCE(l.email_status, '') != 'invalid'
             AND COALESCE(l.qualify_status, '') != 'skip'
             AND COALESCE(l.location_verified, 1) = 1
             AND s.place_key IS NULL
             AND sup.email IS NULL
             AND (
                 COALESCE(l.email_gate_status, '') != 'draft_failed'
                 OR l.business_research_at IS NULL
                 OR l.business_research_at <= ?
             )""",
        (retry_cutoff_iso,),
    ).fetchone()
    return int(row[0] or 0)


def record_discovery_run(conn, *, source: str, query: str, started_at: str,
                         ended_at: str, found_count: int = 0, new_count: int = 0,
                         merged_count: int = 0, with_website_count: int = 0,
                         outcome: str = "ok", detail: str = "") -> None:
    """Append one discovery scan record to the running audit log."""
    conn.execute(
        """INSERT INTO discovery_runs
               (source, query, started_at, ended_at, found_count, new_count,
                merged_count, with_website_count, outcome, detail)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (source, query, started_at, ended_at, int(found_count), int(new_count),
         int(merged_count), int(with_website_count), outcome, detail[:500]),
    )
    conn.commit()


def last_discovery_run(conn) -> dict | None:
    """Return the most recent completed discovery run record, if any."""
    cur = conn.execute(
        """SELECT id, source, query, started_at, ended_at, found_count, new_count,
                  merged_count, with_website_count, outcome, detail
           FROM discovery_runs
           ORDER BY ended_at DESC, id DESC LIMIT 1"""
    )
    row = cur.fetchone()
    if not row:
        return None
    cols = [d[0] for d in cur.description]
    return dict(zip(cols, row))


def recent_discovery_runs(conn, limit: int = 12) -> list[dict]:
    """Return recent discovery log entries newest-first."""
    cur = conn.execute(
        """SELECT id, source, query, started_at, ended_at, found_count, new_count,
                  merged_count, with_website_count, outcome, detail
           FROM discovery_runs
           ORDER BY ended_at DESC, id DESC LIMIT ?""",
        (max(1, int(limit)),),
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def prospect_pipeline_summary(conn) -> dict:
    """High-level running log totals for the Prospects page."""
    count = lambda sql: int(conn.execute(sql).fetchone()[0] or 0)
    last = last_discovery_run(conn)
    return {
        "total_businesses": count("SELECT COUNT(*) FROM leads"),
        "with_website": count("SELECT COUNT(*) FROM leads WHERE website IS NOT NULL AND website != ''"),
        "valid_emails": count("SELECT COUNT(*) FROM leads WHERE email_status = 'valid'"),
        "drafted": count("SELECT COUNT(*) FROM leads WHERE email_gate_status = 'passed'"),
        "contacted": count("SELECT COUNT(*) FROM outreach_sequences"),
        "pending_scan": count_pending_autoprepare(conn),
        "last_discovery_at": last["ended_at"] if last else "",
        "last_discovery_source": last["source"] if last else "",
    }


# ------------------------------------------------------ lead qualifier ----

def leads_for_qualification(conn, query=None, force=False, limit=None,
                            discovery_source=None) -> list:
    """Full rows (as dicts) ready to score. Runs on whatever data exists — the
    qualifier is rule-based and works with or without enrichment. By default
    only leads not yet qualified (this IS the resume behavior); force=True
    re-scores everything (use after tuning QUALIFY thresholds)."""
    sql = "SELECT * FROM leads"
    where, params = [], []
    if query:
        where.append("query = ?")
        params.append(query)
    if discovery_source:
        where.append("discovery_source = ?")
        params.append(discovery_source)
    if not force:
        where.append("qualify_status IS NULL")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY reviews DESC"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def save_qualification(conn, place_key, qualification, now) -> None:
    """Record a qualifier verdict for one lead."""
    q = qualification
    conn.execute(
        """UPDATE leads SET quality_score = ?, service_fit = ?, fit_reason = ?,
               qualify_status = ?, last_seen = ? WHERE place_key = ?""",
        (q.quality_score, q.service_fit, q.fit_reason, q.qualify_status,
         now, place_key),
    )
    conn.commit()


def qualified_leads(conn, service_fit=None, query=None) -> list:
    """Leads marked 'qualified' — this is the outreach list. Optionally
    filtered to one service_fit ('web_development' | 'automation' | 'ai')."""
    sql = "SELECT * FROM leads WHERE qualify_status = 'qualified'"
    params = []
    if service_fit:
        sql += " AND service_fit = ?"
        params.append(service_fit)
    if query:
        sql += " AND query = ?"
        params.append(query)
    sql += " ORDER BY quality_score DESC"
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


# -------------------------------------------------------------- outreach ----
# Stage 2: free email sequences. Three tables — suppressions (permanent,
# checked before every send), outreach_sequences (per-lead state machine),
# outreach_log (a paper trail of every send attempt).

def add_suppression(conn, email, reason, now) -> None:
    """Permanently opt an address out. Never emailed again, no exceptions."""
    conn.execute(
        "INSERT OR REPLACE INTO suppressions (email, reason, added_at) "
        "VALUES (?, ?, ?)",
        (email.lower(), reason, now),
    )
    conn.commit()


def is_suppressed(conn, email) -> bool:
    if not email:
        return True   # no address at all is treated as "cannot send"
    row = conn.execute(
        "SELECT 1 FROM suppressions WHERE email = ?", (email.lower(),)
    ).fetchone()
    return row is not None


def leads_ready_for_outreach(conn, query=None, vertical=None) -> list:
    """Qualified leads with a verified email, not already suppressed or
    already in a sequence. This is the enqueue candidate list."""
    sql = """
        SELECT l.* FROM leads l
        LEFT JOIN outreach_sequences s ON s.place_key = l.place_key
        LEFT JOIN suppressions sup ON sup.email = LOWER(l.email)
        WHERE l.qualify_status = 'qualified'
          AND l.email IS NOT NULL AND l.email != ''
          AND l.email_status = 'valid'
          AND l.email_gate_status = 'passed'
          AND l.llm_emails IS NOT NULL AND l.llm_emails != ''
          AND COALESCE(l.location_verified,1) = 1
          AND s.place_key IS NULL
          AND sup.email IS NULL
    """
    params = []
    if query:
        sql += " AND l.query = ?"
        params.append(query)
    if vertical:
        sql += " AND l.vertical = ?"
        params.append(vertical)
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def enqueue_sequence(conn, place_key, service_fit, now) -> None:
    """Start a new sequence for a lead, due to send step 1 immediately."""
    conn.execute(
        """INSERT OR IGNORE INTO outreach_sequences
               (place_key, service_fit, current_step, status,
                next_send_at, started_at, updated_at)
           VALUES (?, ?, 0, 'active', ?, ?, ?)""",
        (place_key, service_fit, now, now, now),
    )
    conn.commit()


def lead_row(conn, place_key) -> dict | None:
    """One full lead row as a dict, or None if not found."""
    cur = conn.execute("SELECT * FROM leads WHERE place_key = ?", (place_key,))
    cols = [d[0] for d in cur.description]
    row = cur.fetchone()
    return dict(zip(cols, row)) if row else None


def sequence_row(conn, place_key) -> dict | None:
    """One sequence + lead info, regardless of status/timing — live.py's
    inline per-lead pipeline needs this right after enqueueing, when the row
    isn't necessarily 'due' yet by due_sequences()'s definition."""
    cur = conn.execute(
        """SELECT s.place_key, s.service_fit, s.current_step, s.next_send_at,
                  s.first_sent_at, l.name, l.email, l.category, l.fit_reason,
                  l.website, l.llm_emails, l.email_gate_status, l.website_text
           FROM outreach_sequences s JOIN leads l ON l.place_key = s.place_key
           WHERE s.place_key = ?""",
        (place_key,),
    )
    cols = [d[0] for d in cur.description]
    row = cur.fetchone()
    return dict(zip(cols, row)) if row else None


def due_sequences(conn, now, vertical=None, latest=False, limit=None,
                  query=None, order=None) -> list:
    """Active sequences whose next step is due, joined with lead contact
    info. This is the send worklist for one outreach.py pass.

    `vertical` restricts to one business type (service_fit); `query`
    restricts to one campaign (the exact scrape query). `order` picks who
    goes first when `limit` caps the batch: 'latest' (newest-enqueued),
    'score' (highest quality first), default oldest-due-first. `latest=True`
    is the legacy spelling of order='latest'."""
    sql = """SELECT s.place_key, s.service_fit, s.current_step, s.next_send_at,
                    s.first_sent_at, s.started_at, l.name, l.email, l.category,
                    l.fit_reason, l.website, l.llm_emails, l.email_gate_status,
                    l.website_text
             FROM outreach_sequences s JOIN leads l ON l.place_key = s.place_key
             WHERE s.status = 'active' AND s.next_send_at <= ?"""
    params = [now]
    if vertical:
        sql += " AND s.service_fit = ?"
        params.append(vertical)
    if query:
        sql += " AND l.query = ?"
        params.append(query)
    order = "latest" if latest else order
    sql += {"latest": " ORDER BY s.started_at DESC",
            "score": " ORDER BY l.quality_score DESC",
            }.get(order, " ORDER BY s.next_send_at")
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def vertical_counts(conn, now) -> list:
    """[{vertical, active, due_now}] for every business type that has at
    least one active sequence — powers the Outreach page's send-by-type
    launcher (the dropdown + the "only N available" validation)."""
    cur = conn.execute(
        """SELECT COALESCE(service_fit, '(untagged)') AS vertical,
                  COUNT(*) AS active,
                  SUM(CASE WHEN next_send_at <= ? THEN 1 ELSE 0 END) AS due_now
           FROM outreach_sequences WHERE status = 'active'
           GROUP BY vertical ORDER BY vertical""",
        (now,),
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def advance_sequence(conn, place_key, next_step, next_send_at, now,
                     first_sent_at=None) -> None:
    """After a successful send: move to the next step and set when it's due.
    first_sent_at is only written the first time (step 0's actual send time),
    since later steps' delays are anchored to it."""
    conn.execute(
        """UPDATE outreach_sequences SET current_step = ?, next_send_at = ?,
               first_sent_at = COALESCE(first_sent_at, ?),
               last_sent_at = ?, updated_at = ? WHERE place_key = ?""",
        (next_step, next_send_at, first_sent_at, now, now, place_key),
    )
    conn.commit()


def sent_today_count(conn, day: str) -> int:
    """Real sends (not dry-run) logged today — powers the daily send cap."""
    row = conn.execute(
        "SELECT COUNT(*) FROM outreach_log "
        "WHERE status = 'sent' AND dry_run = 0 AND substr(sent_at,1,10) = ?",
        (day,),
    ).fetchone()
    return int(row[0] or 0)


def stop_sequence(conn, place_key, reason, now) -> None:
    conn.execute(
        """UPDATE outreach_sequences SET status = ?, stop_reason = ?,
               updated_at = ? WHERE place_key = ?""",
        ("replied" if reason == "replied" else "stopped", reason, now, place_key),
    )
    conn.commit()


def complete_sequence(conn, place_key, now) -> None:
    conn.execute(
        """UPDATE outreach_sequences SET status = 'completed', updated_at = ?
           WHERE place_key = ?""",
        (now, place_key),
    )
    conn.commit()


def active_sequence_emails(conn) -> list:
    """(place_key, email) for every lead currently in an active sequence —
    the set of addresses to check for replies."""
    return conn.execute(
        """SELECT s.place_key, l.email FROM outreach_sequences s
           JOIN leads l ON l.place_key = s.place_key
           WHERE s.status = 'active' AND l.email IS NOT NULL"""
    ).fetchall()


def log_send(conn, place_key, step, email, subject, status, dry_run, now,
            error=None) -> None:
    conn.execute(
        """INSERT INTO outreach_log
               (place_key, step, email, subject, sent_at, status, dry_run, error)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (place_key, step, email, subject, now, status, int(dry_run), error),
    )
    conn.commit()


def outreach_stats(conn) -> dict:
    """Aggregate counts for the outreach dashboard — one cheap query set."""
    def count(sql, params=()):
        return conn.execute(sql, params).fetchone()[0]

    today = datetime.now().strftime("%Y-%m-%d")
    return {
        "total_leads": count("SELECT COUNT(*) FROM leads"),
        "qualified": count("SELECT COUNT(*) FROM leads WHERE qualify_status='qualified'"),
        "low_priority": count("SELECT COUNT(*) FROM leads WHERE qualify_status='low_priority'"),
        "skipped": count("SELECT COUNT(*) FROM leads WHERE qualify_status='skip'"),
        "active_sequences": count("SELECT COUNT(*) FROM outreach_sequences WHERE status='active'"),
        "replied": count("SELECT COUNT(*) FROM outreach_sequences WHERE status='replied'"),
        "completed": count("SELECT COUNT(*) FROM outreach_sequences WHERE status='completed'"),
        "stopped": count("SELECT COUNT(*) FROM outreach_sequences WHERE status='stopped'"),
        "suppressed": count("SELECT COUNT(*) FROM suppressions"),
        "sent_today": sent_today_count(conn, today),
        "daily_cap": SEQUENCE["daily_send_cap"],
        "dry_run": SEQUENCE["dry_run"],
        "service_fit": {
            fit: count(
                "SELECT COUNT(*) FROM leads WHERE service_fit=? AND qualify_status='qualified'",
                (fit,),
            )
            for fit in ("web_development", "automation", "ai")
        },
    }


def all_sequences(conn) -> list:
    """Every sequence regardless of status, joined with lead info — the
    dashboard's leads/campaign table."""
    cur = conn.execute(
        """SELECT s.place_key, s.service_fit, s.current_step, s.status,
                  s.stop_reason, s.next_send_at, s.last_sent_at,
                  l.name, l.email, l.quality_score, l.category, l.query
           FROM outreach_sequences s JOIN leads l ON l.place_key = s.place_key
           ORDER BY s.updated_at DESC"""
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


# ------------------------------------------------- queue (crash-resume) ----

def clear_queue(conn, query: str) -> None:
    conn.execute("DELETE FROM queue WHERE query = ?", (query,))
    conn.commit()


def enqueue(conn, query: str, listings, now: str) -> None:
    """Add listings as 'pending' work. INSERT OR IGNORE keeps existing status
    (so re-enqueue during a resume never resets a 'done' row)."""
    conn.executemany(
        """INSERT OR IGNORE INTO queue (query, place_key, name, url,
               status, enqueued_at)
           VALUES (?, ?, ?, ?, 'pending', ?)""",
        [(query, l.place_key, l.name, l.url, now) for l in listings],
    )
    conn.commit()


def pending_items(conn, query: str) -> list:
    rows = conn.execute(
        "SELECT name, url, place_key FROM queue WHERE query = ? AND status = 'pending'",
        (query,),
    ).fetchall()
    return [Listing(name=r[0], url=r[1], place_key=r[2]) for r in rows]


def mark_queue(conn, query: str, place_key: str, status: str) -> None:
    conn.execute("UPDATE queue SET status = ? WHERE query = ? AND place_key = ?",
                 (status, query, place_key))
    conn.commit()


# ------------------------------------------------ run_log (rate limit) ----

def record_run(conn, query, started_at, ended_at, extracted, outcome) -> None:
    conn.execute(
        """INSERT INTO run_log (query, started_at, ended_at, extracted, outcome)
           VALUES (?, ?, ?, ?, ?)""",
        (query, started_at, ended_at, extracted, outcome),
    )
    conn.commit()


def extracted_today(conn, day: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(extracted), 0) FROM run_log WHERE substr(started_at,1,10) = ?",
        (day,),
    ).fetchone()
    return int(row[0] or 0)


def last_run_ended(conn) -> str | None:
    row = conn.execute(
        "SELECT MAX(ended_at) FROM run_log WHERE ended_at IS NOT NULL"
    ).fetchone()
    return row[0] if row and row[0] else None


# --------------------------------------------------------------- export ----

class StreamCsv:
    """A CSV that's written row-by-row and flushed to disk immediately, so the
    spreadsheet fills up live during a run and a crash still leaves a valid,
    usable partial file. Missing keys write as blanks; extra keys are ignored."""

    def __init__(self, path, columns):
        self.path = str(path)
        self._f = open(self.path, "w", newline="", encoding="utf-8-sig")
        self._w = csv.DictWriter(self._f, fieldnames=columns,
                                 extrasaction="ignore")
        self._w.writeheader()
        self._f.flush()

    def write(self, row: dict) -> None:
        self._w.writerow(row)
        self._f.flush()   # hit disk now — that's the whole point

    def close(self) -> None:
        self._f.close()


def open_stream(query: str, columns, kind: str = "leads") -> StreamCsv:
    """Open a timestamped streaming CSV for this run."""
    EXPORTS_DIR.mkdir(exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", query.lower()).strip("-")[:50] or "leads"
    path = EXPORTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-{kind}-{slug}.csv"
    return StreamCsv(path, columns)


def export_csv(leads, query: str) -> str:
    """Write a full CSV from a list of leads in one shot (used for re-exports)."""
    EXPORTS_DIR.mkdir(exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", query.lower()).strip("-")[:50] or "leads"
    path = EXPORTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-{slug}.csv"
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=_CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for lead in leads:
            writer.writerow(asdict(lead))
    log.debug("wrote %d rows to %s", len(leads), path)
    return str(path)

# ------------------------------------------------ power dialer & call log ----

CALL_DISPOSITIONS = frozenset({
    "interested",
    "booked",
    "callback",
    "voicemail",
    "no_answer",
    "busy",
    "wrong_number",
    "not_interested",
    "do_not_call",
})

TERMINAL_CALL_STATUSES = frozenset({
    "completed", "busy", "no-answer", "failed", "canceled",
})


def pick_lead_phone(row: dict) -> str:
    """Return the best phone string saved on a lead row."""
    primary = str(row.get("phone") or "").strip()
    if _norm_phone(primary):
        return primary
    raw_extra = str(row.get("website_phones") or "").strip()
    if raw_extra:
        for chunk in re.split(r"[,;\n|]+", raw_extra):
            candidate = chunk.strip()
            if _norm_phone(candidate):
                return candidate
    return ""


def add_call_suppression(conn, phone: str, reason: str, now: str, *,
                         place_key: str = "") -> None:
    norm = _norm_phone(phone)
    if not norm:
        return
    conn.execute(
        """INSERT OR REPLACE INTO call_suppressions
               (phone_norm, place_key, reason, added_at)
           VALUES (?, ?, ?, ?)""",
        (norm, str(place_key or ""), str(reason or "manual"), now),
    )
    conn.commit()


def is_call_suppressed(conn, phone: str) -> bool:
    norm = _norm_phone(phone)
    if not norm:
        return False
    row = conn.execute(
        "SELECT 1 FROM call_suppressions WHERE phone_norm = ?",
        (norm,),
    ).fetchone()
    return row is not None


def calls_today(conn, day: str) -> int:
    """Count outbound dialer attempts placed today (excluding local test calls)."""
    row = conn.execute(
        """SELECT COUNT(*) FROM call_log
           WHERE substr(started_at, 1, 10) = ?
             AND place_key != '__test_call__'
             AND status != 'failed'""",
        (day,),
    ).fetchone()
    return int(row[0] or 0)


def record_call_start(conn, *, place_key: str, business_name: str,
                      to_number: str, from_number: str, agent_number: str,
                      mode: str, call_sid: str, status: str, started_at: str,
                      provider: str = "twilio", error: str = "") -> int:
    cur = conn.execute(
        """INSERT INTO call_log
               (place_key, business_name, to_number, from_number, agent_number,
                mode, provider, call_sid, status, started_at, error)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (place_key, business_name, to_number, from_number, agent_number,
         mode, provider, call_sid, status, started_at, error),
    )
    call_id = int(cur.lastrowid)
    if place_key and place_key != "__test_call__" and status != "failed":
        conn.execute(
            """UPDATE leads
               SET last_called_at = ?,
                   call_count = COALESCE(call_count, 0) + 1
               WHERE place_key = ?""",
            (started_at, place_key),
        )
    conn.commit()
    return call_id


def update_call_status(conn, call_sid: str, *, status: str,
                       duration_s: int | None = None,
                       ended_at: str | None = None,
                       error: str | None = None) -> None:
    if not call_sid:
        return
    sets = ["status = ?"]
    params: list = [str(status or "unknown")]
    if duration_s is not None:
        sets.append("duration_s = ?")
        params.append(max(0, int(duration_s)))
    if ended_at is not None:
        sets.append("ended_at = ?")
        params.append(str(ended_at))
    if error is not None:
        sets.append("error = ?")
        params.append(str(error)[:500])
    params.append(call_sid)
    conn.execute(
        f"UPDATE call_log SET {', '.join(sets)} WHERE call_sid = ?",
        tuple(params),
    )
    conn.commit()


def record_call_disposition(conn, *, place_key: str, disposition: str,
                            now: str, call_id: int | None = None,
                            notes: str = "", callback_at: str = "") -> dict:
    clean_disp = str(disposition or "").strip().lower()
    if clean_disp not in CALL_DISPOSITIONS:
        raise ValueError(f"Unsupported call outcome: {disposition}")
    clean_notes = str(notes or "").strip()[:1000]
    clean_callback = str(callback_at or "").strip()[:40]

    lead_row = conn.execute(
        "SELECT place_key, name, phone, website_phones, email FROM leads WHERE place_key = ?",
        (place_key,),
    ).fetchone()
    if not lead_row:
        raise ValueError("Prospect not found.")
    lead_dict = {
        "place_key": lead_row[0], "name": lead_row[1],
        "phone": lead_row[2], "website_phones": lead_row[3],
        "email": lead_row[4],
    }

    if call_id is not None:
        conn.execute(
            """UPDATE call_log
               SET disposition = ?, notes = ?, callback_at = ?,
                   ended_at = CASE WHEN ended_at = '' THEN ? ELSE ended_at END
               WHERE id = ? AND place_key = ?""",
            (clean_disp, clean_notes, clean_callback, now, int(call_id), place_key),
        )
    else:
        latest = conn.execute(
            "SELECT id FROM call_log WHERE place_key = ? ORDER BY id DESC LIMIT 1",
            (place_key,),
        ).fetchone()
        if latest:
            conn.execute(
                """UPDATE call_log
                   SET disposition = ?, notes = ?, callback_at = ?,
                       ended_at = CASE WHEN ended_at = '' THEN ? ELSE ended_at END
                   WHERE id = ?""",
                (clean_disp, clean_notes, clean_callback, now, int(latest[0])),
            )

    dnc_flag = 1 if clean_disp == "do_not_call" else 0
    conn.execute(
        """UPDATE leads
           SET last_called_at = COALESCE(last_called_at, ?),
               last_call_disposition = ?,
               call_notes = CASE WHEN ? != '' THEN ? ELSE call_notes END,
               callback_at = ?,
               do_not_call = CASE WHEN ? = 1 THEN 1 ELSE COALESCE(do_not_call, 0) END
           WHERE place_key = ?""",
        (now, clean_disp, clean_notes, clean_notes,
         clean_callback if clean_disp == "callback" else "",
         dnc_flag, place_key),
    )

    phone = pick_lead_phone(lead_dict)
    if clean_disp in ("do_not_call", "wrong_number") and phone:
        add_call_suppression(conn, phone, clean_disp, now, place_key=place_key)
    if clean_disp in ("do_not_call", "not_interested"):
        stop_sequence(conn, place_key, f"call_{clean_disp}", now)
    if clean_disp == "do_not_call" and lead_dict.get("email"):
        add_suppression(conn, lead_dict["email"], "call_do_not_call", now)

    conn.commit()
    return {
        "place_key": place_key,
        "disposition": clean_disp,
        "notes": clean_notes,
        "callback_at": clean_callback if clean_disp == "callback" else "",
        "suppressed": clean_disp in ("do_not_call", "wrong_number"),
    }


def _extract_talking_points(row: dict) -> list[str]:
    points: list[str] = []
    fit = str(row.get("fit_reason") or "").strip()
    if fit:
        points.append(fit)
    raw_research = row.get("business_research_json") or ""
    if raw_research:
        try:
            research = json.loads(raw_research)
            for item in research.get("facts") or []:
                if isinstance(item, dict):
                    claim = str(item.get("claim") or "").strip()
                    if claim and claim not in points:
                        points.append(claim)
        except (TypeError, ValueError):
            pass
    raw_emails = row.get("llm_emails") or ""
    if raw_emails and len(points) < 3:
        try:
            draft = json.loads(raw_emails)
            for item in (draft.get("business_research") or {}).get("facts") or []:
                if isinstance(item, dict):
                    claim = str(item.get("claim") or "").strip()
                    if claim and claim not in points:
                        points.append(claim)
        except (TypeError, ValueError):
            pass
    return points[:4]


def get_lead_for_dialer(conn, place_key: str) -> dict | None:
    cur = conn.execute(
        """SELECT place_key, name, category, address, phone, website_phones,
                  website, email, email_status, fit_reason, discovery_source,
                  business_research_json, llm_emails,
                  last_called_at, last_call_disposition,
                  COALESCE(call_count, 0) AS call_count,
                  call_notes, callback_at, COALESCE(do_not_call, 0) AS do_not_call
           FROM leads
           WHERE place_key = ?""",
        (place_key,),
    )
    row = cur.fetchone()
    if not row:
        return None
    cols = [d[0] for d in cur.description]
    item = dict(zip(cols, row))
    item["dial_phone"] = pick_lead_phone(item)
    item["talking_points"] = _extract_talking_points(item)
    item["call_suppressed"] = bool(item["do_not_call"]) or is_call_suppressed(conn, item["dial_phone"])
    item.pop("business_research_json", None)
    item.pop("llm_emails", None)
    return item


def dialer_queue(conn, *, now: str, limit: int = 60,
                 include_called: bool = False) -> list[dict]:
    """Return callable prospects ordered: due callbacks first, then uncalled
    leads with research/websites, then retryable no-answer/voicemail leads."""
    cur = conn.execute(
        """SELECT place_key, name, category, address, phone, website_phones,
                  website, email, email_status, fit_reason, discovery_source,
                  business_research_json, llm_emails,
                  last_called_at, last_call_disposition,
                  COALESCE(call_count, 0) AS call_count,
                  call_notes, callback_at, COALESCE(do_not_call, 0) AS do_not_call
           FROM leads
           WHERE COALESCE(do_not_call, 0) = 0
             AND (COALESCE(phone, '') != '' OR COALESCE(website_phones, '') != '')
           ORDER BY name"""
    )
    cols = [d[0] for d in cur.description]
    suppressed = {
        r[0] for r in conn.execute("SELECT phone_norm FROM call_suppressions").fetchall()
    }
    closed_disps = {"do_not_call", "not_interested", "wrong_number", "booked"}
    out: list[tuple[tuple, dict]] = []
    for raw in cur.fetchall():
        item = dict(zip(cols, raw))
        phone = pick_lead_phone(item)
        norm = _norm_phone(phone)
        if not norm or norm in suppressed:
            continue
        disp = str(item.get("last_call_disposition") or "").strip().lower()
        if disp in closed_disps and not include_called:
            continue
        if disp == "interested" and not include_called:
            continue
        callback_at = str(item.get("callback_at") or "").strip()
        is_due_callback = bool(disp == "callback" and (not callback_at or callback_at <= now))
        is_future_callback = bool(disp == "callback" and callback_at and callback_at > now)
        if is_future_callback and not include_called:
            continue
        called_already = int(item.get("call_count") or 0) > 0
        if called_already and not is_due_callback and not include_called:
            # Allow retryable no_answer / busy / voicemail back in if not called today
            last_day = str(item.get("last_called_at") or "")[:10]
            if disp not in ("no_answer", "busy", "voicemail", "") or last_day == now[:10]:
                continue

        points = _extract_talking_points(item)
        item["dial_phone"] = phone
        item["talking_points"] = points
        item["is_due_callback"] = is_due_callback
        item.pop("business_research_json", None)
        item.pop("llm_emails", None)

        # Sort priority: 0 = due callback, 1 = never called + has talking points,
        # 2 = never called, 3 = retryable follow-up
        if is_due_callback:
            bucket = 0
        elif not called_already and points:
            bucket = 1
        elif not called_already:
            bucket = 2
        else:
            bucket = 3
        sort_key = (bucket, callback_at or "9999", int(item["call_count"]), str(item.get("name") or "").lower())
        out.append((sort_key, item))

    out.sort(key=lambda pair: pair[0])
    return [item for _, item in out[:max(1, int(limit))]]


def recent_calls(conn, *, limit: int = 30) -> list[dict]:
    cur = conn.execute(
        """SELECT id, place_key, business_name, to_number, from_number,
                  agent_number, mode, call_sid, status, disposition,
                  notes, duration_s, callback_at, started_at, ended_at, error
           FROM call_log
           ORDER BY id DESC
           LIMIT ?""",
        (max(1, int(limit)),),
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def dialer_summary(conn, *, day: str, daily_cap: int = 40) -> dict:
    queue = dialer_queue(conn, now=f"{day}T23:59:59", limit=1000)
    today_count = calls_today(conn, day)
    interested = conn.execute(
        "SELECT COUNT(*) FROM leads WHERE last_call_disposition IN ('interested', 'booked')"
    ).fetchone()[0]
    callbacks = sum(1 for row in queue if row.get("is_due_callback"))
    suppressed = conn.execute("SELECT COUNT(*) FROM call_suppressions").fetchone()[0]
    total_calls = conn.execute(
        "SELECT COUNT(*) FROM call_log WHERE place_key != '__test_call__'"
    ).fetchone()[0]
    return {
        "callable_waiting": len(queue),
        "calls_today": int(today_count),
        "daily_cap": int(daily_cap),
        "remaining_today": max(0, int(daily_cap) - int(today_count)),
        "interested_or_booked": int(interested or 0),
        "callbacks_due": int(callbacks),
        "suppressed_numbers": int(suppressed or 0),
        "total_calls_logged": int(total_calls or 0),
    }
