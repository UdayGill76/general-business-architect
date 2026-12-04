"""Reads a vendor's own listing page when someone asks about that vendor (spaces, indoor or
outdoor, parking, rooms, alcohol and DJ policy, menus). One request per vendor, only when
asked, saved for 30 days so later questions cost nothing. Only the page's visible text is
kept, and the answer links back to the page."""

import hashlib
import html as htmllib
import json
import re
import time
from datetime import date
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "vendor_pages"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) GEP-capstone-research/0.1 (academic prototype, reference use)"
MAX_AGE_SECONDS = 30 * 24 * 3600
ALLOWED_HOSTS = ("wedmegood.com", "weddingwire.in", "venuelook.com", "weddingbazaar.com")
# Site navigation and footers carry no facts about the vendor; these markers start the
# useful part of the page on the sites GEP collects from.
START_MARKERS = ("Areas Available", "Starting Price", "About", "Frequently asked questions")


def _visible_text(html: str) -> str:
    text = re.sub(r"<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip()


def _trim(text: str, limit: int = 12000) -> str:
    starts = [text.find(m) for m in START_MARKERS if text.find(m) >= 0]
    if starts:
        text = text[max(0, min(starts) - 400):]
    return text[:limit]


def page_text(url: str) -> tuple[str | None, str | None]:
    """(text, checked_on) for a vendor page, from the cache or one fetch. (None, None)
    when the URL is not a vendor site GEP collects from, or the page cannot be read."""
    if not url or not any(host in url for host in ALLOWED_HOSTS):
        return None, None
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / (hashlib.sha1(url.encode()).hexdigest() + ".json")
    if path.exists() and time.time() - path.stat().st_mtime < MAX_AGE_SECONDS:
        cached = json.loads(path.read_text(encoding="utf-8"))
        return cached["text"], cached["checked_on"]
    try:
        import httpx

        resp = httpx.get(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en-IN,en"}, timeout=20,
                         follow_redirects=True)
        resp.raise_for_status()
    except Exception:
        return None, None
    text = _trim(_visible_text(resp.text))
    checked_on = date.today().isoformat()
    path.write_text(json.dumps({"url": url, "checked_on": checked_on, "text": text}, ensure_ascii=False),
                    encoding="utf-8")
    return text, checked_on


def snippets(text: str, question: str, limit: int = 3) -> list[str]:
    """Sentences from the page that share words with the question, for when no LLM is
    available to read the page: the reader still sees the relevant lines, verbatim."""
    words = {w for w in re.findall(r"[a-z]{4,}", question.lower())} - {"what", "does", "have", "venue", "there",
                                                                        "with", "this", "that", "they", "will"}
    synonyms = {"indoor": {"indoor", "outdoor", "lawn", "banquet"}, "outdoor": {"indoor", "outdoor", "lawn"},
                "alcohol": {"alcohol", "liquor", "drinks"}, "parking": {"parking", "valet"},
                "rooms": {"rooms", "room", "stay"}, "capacity": {"seating", "floating", "guests"}}
    for word in list(words):
        words |= synonyms.get(word, set())
    pieces = re.split(r"(?<=[.!?])\s+|\s{2,}|(?<=\)) (?=[A-Z])", text)
    scored = [(sum(w in p.lower() for w in words), p.strip()) for p in pieces if 20 < len(p) < 400]
    return [p for score, p in sorted(scored, key=lambda s: -s[0]) if score][:limit]
