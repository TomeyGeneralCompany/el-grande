"""Copyright (c) 2026 Tomey General Company, LLC. All rights reserved."""

from __future__ import annotations

from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
import re

import httpx

from config import ENRICH
from enrichment import email_finder


@dataclass
class EnrichResult:
    place_key: str
    email: str | None = None
    all_emails: list[str] = field(default_factory=list)
    source: str | None = None
    status: str = "no_email"
    socials: dict[str, str] = field(default_factory=dict)
    phones: list[str] = field(default_factory=list)
    page_text: str | None = None
    business_name: str | None = None


class _IdentityParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.og_site_name = ""
        self.title = ""
        self.h1 = ""
        self._capture: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "meta":
            prop = attr_map.get("property", "").lower() or attr_map.get("name", "").lower()
            if prop in ("og:site_name", "application-name") and attr_map.get("content") and not self.og_site_name:
                self.og_site_name = attr_map["content"].strip()
        elif t == "title" and not self.title:
            self._capture = "title"
            self._buf = []
        elif t == "h1" and not self.h1:
            self._capture = "h1"
            self._buf = []

    def handle_data(self, data):
        if self._capture:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if self._capture and tag.lower() == self._capture:
            text = " ".join("".join(self._buf).split())
            if self._capture == "title":
                self.title = text
            elif self._capture == "h1":
                self.h1 = text
            self._capture = None
            self._buf = []


def _business_name_of(html_text: str) -> str:
    parser = _IdentityParser()
    try:
        parser.feed(str(html_text or ""))
    except Exception:
        return ""
    if parser.og_site_name and len(parser.og_site_name) <= 100:
        return parser.og_site_name
    for raw in (parser.title, parser.h1):
        if not raw:
            continue
        cleaned = re.split(r"\s+[|\-–—•:]\s+", raw, maxsplit=1)[0].strip()
        if 2 <= len(cleaned) <= 100 and cleaned.lower() not in {"home", "welcome", "index"}:
            return cleaned
    return ""


def _text_of(html_text: str, cap: int = 8000) -> str:
    cleaned = re.sub(r"<(script|style|noscript|svg|head)[^>]*>.*?</\1>", " ",
                     str(html_text or ""), flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = " ".join(unescape(cleaned).split())
    return cleaned[:cap]


def _fetch(client: httpx.Client, url: str) -> str | None:
    try:
        resp = client.get(url, follow_redirects=True)
    except httpx.HTTPError:
        return None
    if resp.status_code >= 400:
        return None
    ctype = (resp.headers.get("content-type") or "").lower()
    if ctype and "html" not in ctype and "text" not in ctype:
        return None
    limit = int(ENRICH.get("max_bytes", 1_500_000))
    return resp.text[:limit]


def harvest_site(place_key: str, website: str | None) -> EnrichResult:
    """Crawl a prospect's homepage and contact/about pages for emails, phones, and text."""
    url = str(website or "").strip()
    if not url:
        return EnrichResult(place_key=place_key, status="no_website")
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url

    site_host = email_finder.domain_of(url)
    timeout_s = float(ENRICH.get("timeout_s", 12.0))
    headers = {"User-Agent": ENRICH.get("user_agent", "ElGrandeBot/1.0")}

    with httpx.Client(timeout=timeout_s, headers=headers) as client:
        home_html = _fetch(client, url)
        if not home_html:
            return EnrichResult(place_key=place_key, status="unreachable")

        business_name = _business_name_of(home_html)
        home_text = _text_of(home_html)
        socials = email_finder.social_links_from_html(home_html, url)
        phones = email_finder.phones_from_html(home_html)
        found_emails: list[str] = []
        email_sources: dict[str, str] = {}

        for addr in email_finder.emails_from_html(home_html):
            found_emails.append(addr)
            email_sources.setdefault(addr, "homepage")

        max_subpages = int(ENRICH.get("max_subpages", 3))
        hints = tuple(ENRICH.get("contact_hints", ("contact", "about", "team", "quote")))
        extra_texts = [home_text] if home_text else []

        for sub_url in email_finder.contact_links(home_html, url, hints)[:max_subpages]:
            sub_html = _fetch(client, sub_url)
            if not sub_html:
                continue
            for addr in email_finder.emails_from_html(sub_html):
                found_emails.append(addr)
                email_sources.setdefault(addr, sub_url)
            for p in email_finder.phones_from_html(sub_html):
                if p not in phones and len(phones) < 6:
                    phones.append(p)
            for plat, link in email_finder.social_links_from_html(sub_html, sub_url).items():
                socials.setdefault(plat, link)
            sub_text = _text_of(sub_html, cap=3000)
            if sub_text:
                extra_texts.append(sub_text)

    best, ranked = email_finder.pick_best(found_emails, site_host)
    combined_text = " ".join(extra_texts).strip()[:10000] or None
    return EnrichResult(
        place_key=place_key,
        email=best,
        all_emails=ranked,
        source=email_sources.get(best) if best else None,
        status="enriched" if best else "no_email",
        socials=socials,
        phones=phones,
        page_text=combined_text,
        business_name=business_name or None,
    )
