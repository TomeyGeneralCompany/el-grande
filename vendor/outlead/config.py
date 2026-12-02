"""
Control panel for the scraper. EVERY tunable lives here — timeouts, delays,
selectors, paths. If Google changes something or a run feels too fast/slow,
this is the only file to touch. No other module hardcodes these values.
"""

import os
import re
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------- paths ----
BASE_DIR = Path(__file__).parent
OUTLEAD_HOME = Path(os.environ.get("OUTLEAD_HOME", str(BASE_DIR)))

# Loads a local .env file (SMTP_EMAIL / SMTP_APP_PASSWORD) into the real
# environment if one exists at the project root — path given explicitly so
# this works regardless of the directory a script is launched from. .env is
# gitignored — never commit real credentials. A missing .env is a silent
# no-op (fine for every script except outreach.py --live, which needs these
# two variables set).
load_dotenv(os.environ.get("OUTLEAD_ENV_FILE", str(BASE_DIR / ".env")))
LOGS_DIR = OUTLEAD_HOME / "logs"
# Dedicated Chrome profile so a one-time manual login persists across runs
# (defeats Google's logged-out "sign in to see more" feed truncation).
# Never commit this folder — it holds live session cookies. Use a BURNER
# Google account here, never a personal or business one.
PROFILE_DIR = OUTLEAD_HOME / "profile"
DB_PATH = OUTLEAD_HOME / "leads.db"      # SQLite store (dedupe + accumulation)
EXPORTS_DIR = OUTLEAD_HOME / "exports"   # CSV spreadsheets, one per run

# -------------------------------------------------------------- browser ----
BROWSER = {
    # Headed by default: less detectable than headless, and you can watch it work.
    "headless": False,
    "viewport": {"width": 1366, "height": 850},
    "locale": "en-US",
    # A real, current Chrome-on-Windows user agent (no "HeadlessChrome" marker).
    "user_agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
}

# ------------------------------------------------- timeouts (milliseconds) ----
# Per-action budgets: a slow step fails fast and retries instead of hanging the run.
TIMEOUTS_MS = {
    "page_load": 30_000,       # full page navigation
    "element_wait": 10_000,    # waiting for a specific element to appear
    "click": 10_000,           # a single click action
    "search_results": 20_000,  # from pressing Enter to results feed visible
    "warmup": 60_000,          # first Maps load of the session (cold start)
}

# ----------------------------------------------------- delays (seconds) ----
# All randomized ranges — the humanizer draws from these, never fixed values.
DELAYS_S = {
    "between_keystrokes": (0.05, 0.18),   # typing speed, per character
    "before_action": (0.4, 1.2),          # small pause before any click/press
    "after_search": (2.0, 3.5),           # let results settle after searching
    "reading_pause": (1.5, 3.5),          # general "human is looking" pause
    "between_scrolls": (1.8, 3.4),        # feed scroll pacing (research: <1.5s
                                          # fixed intervals get soft-banned fast)
    "between_listings": (1.4, 3.0),       # pause between opening each listing
}

# ------------------------------------------------------------ collector ----
COLLECTOR = {
    "max_scrolls": 60,     # hard ceiling; ~120-result cap needs ~20 scrolls
    "stall_limit": 4,      # scrolls with no new results before we nudge
    "nudge_limit": 2,      # nudges before the long-cooldown last resort
    "progress_every": 3,   # print a progress line every N scrolls
    # Last resort when nudges fail: Google sometimes throttles feed paging
    # briefly. One long cooldown usually revives it; only then accept partial.
    "cooldown_s": (15.0, 25.0),
}

# ------------------------------------------------------------ selectors ----
# Layered: try stable attributes (role/aria/id) first, class names last.
# Verify with the --smoke run before long sessions — Google shuffles class names.
SELECTORS = {
    # Comma = fallback chain, most stable first. Google's new Maps UI (seen
    # 2026-07) dropped #searchboxinput; input[name="q"] survives both DOMs.
    "search_input": 'input[name="q"], #searchboxinput',
    "results_feed": 'div[role="feed"]',
    "result_card": 'a[href*="/maps/place/"]',
    # Exact text confirmed in the new UI (2026-07); we match a loose substring
    # in case Google tweaks punctuation.
    "end_of_list_text": "reached the end of the list",
    # When a query matches exactly one business, Maps skips the feed and opens
    # the place page directly. h1 inside the main panel identifies that case.
    "place_title": 'h1.DUwDvf, div[role="main"] h1',
    # Consent page (region-dependent; usually EU). Ordered by preference.
    "consent_buttons": [
        'button[aria-label="Accept all"]',
        'button[aria-label="Reject all"]',
        'form[action*="consent"] button',
    ],
}

# ------------------------------------------------------- review capture ----
# Reviews are the best raw material for outreach copy: what customers SAY
# about a business beats what the business says about itself. They're also
# the most expensive field we collect — they sit behind a tab click and a
# lazy-loading panel — so this only runs when the 'reviews_text' field group
# is switched on, and never blocks a lead from being saved if it fails.
REVIEWS = {
    "max_per_lead": 12,         # cap; more reviews = more scrolling = more risk
    # The mix is the point. All praise and there's no weakness to pitch; all
    # complaints and the email reads as an accusation. We open with something
    # true and good, then name the gap.
    "negative_target": 6,       # reviews at or below negative_max_stars
    "positive_target": 5,       # reviews at or above positive_min_stars
    "negative_max_stars": 3,    # Google reviews are whole stars: 1, 2, 3
    "positive_min_stars": 4,
    "scroll_rounds": 3,         # the lazy panel loads ~8-10 per round
    # A safety bound on hostile input, NOT formatting. Quotes are stored whole
    # so they can be quoted; the token budget lives at the prompt (LLM below).
    "max_chars_each": 2000,
    "panel_timeout_ms": 8000,   # give up on the panel rather than hang the run
    "tab_attempts": 4,          # the tab strip hydrates after the h1 does
    "tab_wait_ms": 600,         # pause between those attempts
    "scroll_wait_ms": 900,      # let each lazy-load land before scrolling again
    "expand_more": True,        # click "More" for untruncated review text
    "expand_passes": 3,         # expanding re-renders; later cards need another go
    "expand_wait_ms": 700,      # time for the expanded text to render
    # Maps sorts by "Most relevant", which is nearly all praise. The complaints
    # are the buying signal, so fetch a few of the worst on purpose.
    "include_lowest_rated": True,
    # A third pass sorted by Newest. Lowest-rating finds a business's worst
    # reviews EVER and those skew old — six Manchester plumbers had complaints
    # and not one was recent enough to quote. Maps has no date filter, only
    # this sort, so recency means "sort newest, stop at the cutoff".
    "include_newest": True,
    "max_age_months": 18,       # capture window; the gate's quoting window is
                                # evidence_max_age_months per vertical, and is
                                # deliberately tighter so it can be tuned
                                # without re-scraping

    "lowest_rated_max": 3,      # kept first, so the char budget can't drop them
    "sort_wait_ms": 1200,       # list re-sort after picking an option
    "menu_timeout_ms": 2500,    # wait for the sort menu to render
    "sort_attempts": 2,         # the first click silently misses sometimes
    "sort_verify_max_stars": 3,  # top of a lowest-first list must be <= this
    "sort_verify_timeout_ms": 5000,  # how long to wait for the re-sort to land
    "sort_poll_ms": 400,        # how often to check while waiting
}

# ---------------------------------------------------------- reliability ----
# Retry only TRANSIENT failures (slow loads); backoff grows 2s -> 4s -> 8s
# with jitter so we never hammer a struggling page. Blocks are never retried.
RETRY = {
    "attempts": 3,          # total tries for a transient failure
    "base_delay_s": 2.0,    # first backoff wait
    "max_delay_s": 20.0,    # ceiling on backoff
}

# Rate discipline — protects the IP/account from throttling (the thing that
# bit us in testing). Tunable; raise the cap once we trust a proxy/rotation.
RATE = {
    "between_runs_s": 60,       # minimum gap between runs (waits out remainder)
    "daily_listing_cap": 500,  # max listings extracted per calendar day
}

# ---------------------------------------------------- email enrichment ----
# Visiting business websites (NOT Google) to find contact emails. Different
# domains, so we can safely run many in parallel — that's the speed win.
ENRICH = {
    "workers": 8,               # sites fetched in parallel (different servers)
    "page_timeout_s": 12.0,     # per-request network timeout
    "site_budget_s": 25.0,      # total time allowed per site (all pages)
    "max_pages": 4,             # homepage + up to 3 contact-ish pages
    "max_bytes": 2_000_000,     # ignore/trim pages larger than this (~2 MB)
    # Link text/URL hints that suggest a page likely to hold an email.
    "contact_hints": ["contact", "about", "team", "connect", "reach", "staff"],
    "user_agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
}

MAPS_URL = "https://www.google.com/maps"

# ---------------------------------------------------- lead qualifier ----
# Phase 2, stage 1: score + segment leads BEFORE any outreach. Pure rules over
# fields we already scraped — no LLM, no network calls, runs instantly.
QUALIFY = {
    # Point values added to quality_score (0-100, clamped) per signal present.
    "points": {
        "email_valid": 30,      # a verified, deliverable email
        "email_risky": 15,      # an email exists but domain looks shaky
        "has_phone": 10,        # Maps phone OR a phone found on the website
        "has_website": 10,
        "has_social": 5,        # at least one social profile found
        "rating_4": 10,         # rating >= rating_good
        "rating_45": 5,         # extra, rating >= rating_great
        "reviews_20": 10,       # reviews >= reviews_established
        "reviews_100": 5,       # extra, reviews >= reviews_popular
        "open_now": 5,          # open_state == "Open"
        # From captured reviews (opt-in 'reviews_text' group; 0 when absent):
        "review_pain": 15,      # a customer complained they couldn't get through
                                # — the prospect's own market proving the pain
        "owner_engaged": 5,     # the owner replies to reviews = reachable, cares
    },
    "rating_good": 4.0,
    "rating_great": 4.5,
    "reviews_established": 20,
    "reviews_popular": 100,
    "reviews_high_volume": 50,   # threshold used for service_fit tiering
    "min_qualified_score": 30,   # below this -> qualify_status = "low_priority"
}

# ---------------------------------------------------------- outreach ----
# Phase 2, stage 2: free email sequences with automatic stop-on-reply.
#
# Credentials are NEVER stored here (this file is committed to git). Set
# these as environment variables before running outreach.py:
#   SMTP_EMAIL          the sending address, e.g. yourname@gmail.com
#   SMTP_APP_PASSWORD   a Gmail "App Password" (NOT your normal password) —
#                       create one at https://myaccount.google.com/apppasswords
#                       (requires 2-Step Verification to be turned on first)
SMTP = {
    "host": os.environ.get("SMTP_HOST", "smtp.gmail.com"),
    "port": int(os.environ.get("SMTP_PORT", "587")),
    "imap_host": os.environ.get("IMAP_HOST", "imap.gmail.com"),
    "imap_port": int(os.environ.get("IMAP_PORT", "993")),
}

# Who your emails come from. Shown in every footer — an honest sender
# identity and a working opt-out are required for basic CAN-SPAM compliance.
# Set these in .env (see .env.example); the defaults below are placeholders
# and the sender refuses to run live until you replace them.
OUTREACH_IDENTITY = {
    "from_name": os.environ.get("OUTREACH_FROM_NAME", "Matthew DeVall"),
    "title": os.environ.get("OUTREACH_TITLE", "Operator"),
    "business_name": os.environ.get("OUTREACH_BUSINESS_NAME", "All By DeVoll"),
    "tagline": os.environ.get("OUTREACH_TAGLINE", "").strip(),
    "location": os.environ.get("OUTREACH_LOCATION", "").strip(),
    "phone": os.environ.get("OUTREACH_PHONE", ""),
    "email": os.environ.get("OUTREACH_CONTACT_EMAIL") or os.environ.get("SMTP_EMAIL", ""),
    # Store the host/path only; renderers add https:// when making links.
    "website": (os.environ.get("OUTREACH_WEBSITE", "example.com")
                .strip().removeprefix("https://").removeprefix("http://").strip("/")),
    "calendly_url": os.environ.get("OUTREACH_BOOKING_URL",
                                   "https://calendly.com/your-handle/intro-call"),
    "reply_note": os.environ.get(
        "OUTREACH_REPLY_NOTE",
        "Not a fit? Just reply UNSUBSCRIBE and I'll show myself out for "
        "good — no hard feelings."),
}

# True while OUTREACH_IDENTITY is still the shipped placeholder — the live
# send path checks this so a fresh clone can never email strangers signed
# "Your Name" with someone else's booking link.
IDENTITY_IS_PLACEHOLDER = (
    OUTREACH_IDENTITY["from_name"] == "Your Name"
    or OUTREACH_IDENTITY["business_name"] == "Your Company"
)

# WHAT YOU SELL. This is the only description of your offer in the system —
# the LLM writes every email from it (enrichment/llm_writer.py), so make it
# concrete. Two sentences beats a paragraph. Set in .env.
_DEFAULT_OUTREACH_SERVICES = {
    "cleanouts": "low-cost cleanouts and removal of old stock and fixtures",
    "routine_trash": "scheduled business trash pickup",
    "scrap_metal": "scrap metal collection for welders and contractors",
    "construction_debris": "construction debris and trash removal",
    "vehicle_maintenance": "business vehicle service and maintenance",
    "snow_removal": "commercial snow plowing and winter lot clearing",
}
_DEFAULT_SERVICE_KEYWORDS = {
    "cleanouts": ["cleanout", "old", "stock", "fixture", "jewelry", "display"],
    "routine_trash": ["routine", "trash", "pickup", "waste"],
    "scrap_metal": ["scrap", "metal", "welding", "welder", "fabrication"],
    "construction_debris": ["construction", "debris", "job-site", "contractor"],
    "vehicle_maintenance": ["vehicle", "servicing", "maintenance", "fleet"],
    "snow_removal": ["snow", "plowing", "plow", "winter", "lot clearing"],
}
_SERVICE_STOPWORDS = frozenset({
    "and", "for", "the", "with", "from", "into", "your", "their", "local",
    "business", "commercial", "service", "services", "options", "support",
})


def parse_outreach_services(raw: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Parse semicolon- or newline-separated operator services into (catalog, keywords)."""
    services: dict[str, str] = {}
    keywords: dict[str, list[str]] = {}
    entries = [part.strip() for part in re.split(r"[;\n]+", str(raw or "")) if part.strip()]
    for index, entry in enumerate(entries, start=1):
        if ":" in entry:
            raw_id, desc = entry.split(":", 1)
            slug = re.sub(r"[^a-z0-9]+", "_", raw_id.strip().lower()).strip("_")
            description = desc.strip()
        else:
            description = entry
            slug = re.sub(r"[^a-z0-9]+", "_", description.lower()).strip("_")[:32].strip("_")
        if not description:
            continue
        if not slug:
            slug = f"service_{index}"
        base_slug = slug
        suffix = 2
        while slug in services:
            slug = f"{base_slug}_{suffix}"
            suffix += 1
        services[slug] = description
        tokens = [
            tok for tok in re.findall(r"[a-z]{4,}", f"{slug.replace('_', ' ')} {description}".lower())
            if tok not in _SERVICE_STOPWORDS
        ]
        if not tokens:
            tokens = re.findall(r"[a-z0-9]{2,}", description.lower()) or [slug]
        deduped = list(dict.fromkeys(tokens))
        keywords[slug] = deduped
    return services, keywords


_CUSTOM_SERVICES, _CUSTOM_SERVICE_KEYWORDS = parse_outreach_services(
    os.environ.get("OUTREACH_SERVICES", "")
)

OUTREACH_OFFER = {
    "what_you_sell": os.environ.get(
        "OUTREACH_WHAT_YOU_SELL",
        "All By DeVoll is a mobile mechanic service based in Manistee County. We also provide cleanouts and removal of old stock and fixtures, scheduled business trash pickup, scrap metal collection, construction debris removal, business vehicle service and maintenance, and commercial snow plowing and winter lot clearing."),
    # Service descriptions are the operator-editable catalog used by the
    # deterministic controller assessment and the required intro paragraph.
    "services": _CUSTOM_SERVICES or _DEFAULT_OUTREACH_SERVICES,
    "service_keywords": _CUSTOM_SERVICE_KEYWORDS or _DEFAULT_SERVICE_KEYWORDS,
    # Keep the business value claim careful: no invented savings or fixed
    # quote. The owner can set the exact offer in El Grande Settings.
    "angle": os.environ.get(
        "OUTREACH_ANGLE",
        "offer a practical, lower-cost option for routine removal and maintenance; never invent a price or savings amount."),
}

# Operator-editable template sections configured during first-run setup or
# Settings. Blank values preserve the built-in template defaults.
OUTREACH_TEMPLATE = {
    "greeting": os.environ.get("OUTREACH_TEMPLATE_GREETING", "").strip(),
    "business_intro": os.environ.get("OUTREACH_TEMPLATE_INTRO", "").strip(),
    "research_intro": os.environ.get("OUTREACH_TEMPLATE_RESEARCH_INTRO", "").strip(),
    "invitation": os.environ.get("OUTREACH_TEMPLATE_INVITATION", "").strip(),
    "closing": os.environ.get("OUTREACH_TEMPLATE_CLOSING", "").strip(),
    "subjects": [
        item.strip()
        for item in os.environ.get("OUTREACH_TEMPLATE_SUBJECTS", "").split("|")
        if item.strip()
    ],
    "model_instructions": os.environ.get("OUTREACH_MODEL_INSTRUCTIONS", "").strip(),
}

# ------------------------------------------------ mailbox verification ----
# Reoon Email Verifier (free tier: recurring monthly credits + API access).
# POWER mode asks the mail server whether the INDIVIDUAL inbox exists — the
# check our MX-only validation can't do — so non-existent addresses never
# get enqueued and never bounce. Needs REOON_API_KEY in .env; without it (or
# when credits run out / API is down) verification quietly falls back to the
# existing MX-based verdicts.
MAILBOX_VERIFY = {
    "enabled": True,
    "mode": "power",           # 'power' = real inbox check ('quick' can't)
    "timeout_s": 30.0,         # power mode can take a while on slow servers
    "catch_all_ok": False,     # catch-all domains can't be proven real ->
                               # 'risky' (kept out of outreach) unless True
}

# ---------------------------------------------------- LLM email writer ----
# The LLM writes each lead's ENTIRE 3-step sequence from that lead's real
# data (enrichment/llm_writer.py); validated output is stored on the lead and
# is the only thing the send path will send. Requires the El Grande Qwen controller.
# (never here). Without it, leads simply have no emails yet and sends skip
# loudly instead of falling back to canned copy.
LLM = {
    "enabled": True,
    "model": "qwen3:4b",           # runs locally through El Grande's controller
    "timeout_s": 7200.0,
    "max_site_chars": 3500,        # how much website text the model sees
    "min_site_chars": 200,         # thinner than this -> model leans on trade+city
    # Reviews are stored in full; this is how much of them the model pays for.
    "review_count": 6,             # complaints come first, so they survive this
    "review_chars_total": 1800,
    "judge_max_tokens": 300,       # the gate's verdict is a small JSON object
    # A classifier, not a writer. Any creativity here shows up as the same
    # business qualifying on one run and not the next.
    "judge_temperature": 0.0,
    "budget_usd": 0.0,
}

# The ONLY address the dashboard's "send test email" button can ever reach.
# Read once from the environment and never influenced by request data, so no
# amount of clicking (or a crafted request) can point a test at a real lead.
# Put YOUR OWN inbox here via .env — it exists so you can see exactly what a
# lead would receive. Defaults to the SMTP account itself.
TEST_SEND_ADDRESS = (os.environ.get("TEST_SEND_ADDRESS")
                     or os.environ.get("SMTP_EMAIL", ""))

def _env_int(name: str, default: int, *, minimum: int = 1, maximum: int = 500) -> int:
    raw = str(os.environ.get(name, "") or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


SEQUENCE = {
    # Day offsets from the first send; first entry must be 0.
    "step_delay_days": [0, 3, 7],
    # Configurable in Settings (OUTREACH_DAILY_SEND_CAP). Defaults to 20/day
    # for safe deliverability on a fresh inbox; raise gradually as warm-up builds.
    "daily_send_cap": _env_int("OUTREACH_DAILY_SEND_CAP", 20, minimum=1, maximum=500),
    # Max un-prepared prospects researched, verified, qualified, and drafted by
    # Qwen per 15-minute background autopilot pass before sending due emails.
    "autodraft_batch": _env_int("OUTREACH_AUTODRAFT_BATCH", 3, minimum=1, maximum=50),
    # Wait this many hours before retrying a prospect whose draft failed a gate.
    "draft_retry_cooldown_hours": _env_int("OUTREACH_DRAFT_RETRY_HOURS", 6, minimum=1, maximum=168),
    "between_sends_s": (8.0, 20.0),   # human-like pacing between sends
    "reply_check_window_days": 30,    # how far back IMAP looks for replies
    "dry_run": False,                 # real sending armed — see the --live /
                                      # "send for real" checkbox as the second key
}

# ---------------------------------------------------- autonomous discovery ----
# Compiles business + website lists from the Chamber of Commerce and Google
# listings once a day (or whenever the pending queue runs dry), keeping a
# deduplicated running log in SQLite so the 15-minute loop scans websites for
# public emails without re-researching businesses every pass.
DISCOVERY = {
    "enabled": os.environ.get("OUTREACH_DISCOVERY_ENABLED", "1").strip() != "0",
    "interval_hours": _env_int("OUTREACH_DISCOVERY_INTERVAL_HOURS", 24, minimum=1, maximum=168),
    "empty_cooldown_hours": _env_int("OUTREACH_DISCOVERY_EMPTY_COOLDOWN_HOURS", 2, minimum=1, maximum=48),
    "chamber_enabled": os.environ.get("OUTREACH_CHAMBER_ENABLED", "1").strip() != "0",
    "chamber_batch_limit": _env_int("OUTREACH_CHAMBER_BATCH_LIMIT", 100, minimum=10, maximum=500),
    "google_queries_per_cycle": _env_int("OUTREACH_GOOGLE_QUERIES_PER_CYCLE", 2, minimum=1, maximum=10),
    "google_limit_per_query": _env_int("OUTREACH_GOOGLE_LIMIT_PER_QUERY", 30, minimum=5, maximum=100),
    "custom_queries": [
        part.strip()
        for part in re.split(r"[;\n]+", os.environ.get("OUTREACH_DISCOVERY_QUERIES", ""))
        if part.strip()
    ],
}

# ---------------------------------------------- power dialer / live bridge ----
# Click-to-bridge outbound calling over Twilio REST API (inline TwiML — no
# public webhook server or port forwarding required on your laptop).
# Credentials are optional; email outreach keeps working normally without them.
DIALER = {
    "provider": "twilio",
    "twilio_account_sid": os.environ.get("TWILIO_ACCOUNT_SID", "").strip(),
    "twilio_auth_token": os.environ.get("TWILIO_AUTH_TOKEN", "").strip(),
    "from_number": os.environ.get("TWILIO_FROM_NUMBER", "").strip(),
    "agent_phone": (
        os.environ.get("OUTREACH_DIALER_AGENT_PHONE", "").strip()
        or os.environ.get("OUTREACH_PHONE", "").strip()
    ),
    # "prospect_first": dials prospect from your business number and rings your
    #                   phone the moment they pick up.
    # "agent_first":    rings your phone first, whispers business name, then
    #                   dials the prospect with zero pickup delay.
    "mode": (
        os.environ.get("OUTREACH_DIALER_MODE", "prospect_first").strip()
        if os.environ.get("OUTREACH_DIALER_MODE", "prospect_first").strip()
        in ("prospect_first", "agent_first")
        else "prospect_first"
    ),
    "daily_call_cap": _env_int("OUTREACH_DIALER_DAILY_CAP", 40, minimum=1, maximum=500),
    "whisper": os.environ.get("OUTREACH_DIALER_WHISPER", "1").strip() != "0",
    "call_window_start_hour": _env_int("OUTREACH_DIALER_START_HOUR", 8, minimum=0, maximum=23),
    "call_window_end_hour": _env_int("OUTREACH_DIALER_END_HOUR", 20, minimum=1, maximum=24),
    "dial_timeout_s": _env_int("OUTREACH_DIALER_TIMEOUT_S", 25, minimum=10, maximum=60),
}
