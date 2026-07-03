"""The 6 tool functions. Every tool returns a freshness envelope:

    {"data": ..., "fetched_at": "<iso>", "age_minutes": N, "from_cache": bool}

Tools are cache-first (per-user cache via the storage backend); pass
max_age_minutes=0 to force a live fetch. `_client` kwargs are test seams.
"""
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

from .errors import AuthError
from .learn import LearnClient
from .timeutil import format_local

DEFAULT_MAX_AGE_MINUTES = 60


# ── cache envelope ───────────────────────────────────────────────────────────

def _envelope(data, fetched_at, from_cache):
    age = (datetime.now(timezone.utc) - fetched_at).total_seconds() / 60.0
    return {
        "data": data,
        "fetched_at": fetched_at.isoformat(),
        "age_minutes": max(0, round(age)),
        "from_cache": from_cache,
    }


def _cached(storage, user_id, key, fetch_fn, max_age_minutes):
    if max_age_minutes and max_age_minutes > 0:
        hit = storage.get_cache(user_id, key)
        if hit:
            data, fetched_at = hit
            age = (datetime.now(timezone.utc) - fetched_at).total_seconds() / 60.0
            if age <= max_age_minutes:
                return _envelope(data, fetched_at, True)
    data = fetch_fn()
    storage.set_cache(user_id, key, data)
    return _envelope(data, datetime.now(timezone.utc), False)


# ── client factories (AuthError when cookies absent) ────────────────────────

def _make_learn(storage, user_id, config):
    cookies = storage.get_cookies(user_id, "learn")
    if cookies is None:
        raise AuthError("learn", "no cookies stored — log in and export learn cookies")
    return LearnClient(cookies, config)


# ── HTML helpers (ported from fetch_announcements.py) ───────────────────────

class _HTMLStripper(HTMLParser):
    def __init__(self):
        super().__init__()
        self._text = []

    def handle_data(self, data):
        self._text.append(data)

    def get_text(self):
        return " ".join(self._text).strip()


def strip_html(html_str):
    if not html_str:
        return ""
    stripper = _HTMLStripper()
    stripper.feed(html_str)
    return stripper.get_text()


def first_sentences(text, n=2):
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    result = " ".join(sentences[:n])
    if len(result) > 300:
        result = result[:297] + "..."
    return result


# ── Tool 1: announcements ────────────────────────────────────────────────────

def get_announcements(storage, user_id="default", max_age_minutes=DEFAULT_MAX_AGE_MINUTES,
                      since_days=None, _client=None):
    def fetch():
        config = storage.get_config(user_id)
        tz_name = config.get("timezone") or "UTC"
        client = _client or _make_learn(storage, user_id, config)
        rows = []
        for course in client.get_active_courses():
            for item in client.get_announcements(course["id"]):
                body = item.get("Body")
                body_html = body.get("Html", "") if isinstance(body, dict) else ""
                start_date = item.get("StartDate", "")
                rows.append({
                    "course": course["name"],
                    "title": item.get("Title", ""),
                    "date_utc": start_date,
                    "date_local": format_local(start_date, tz_name) or "N/A",
                    "preview": first_sentences(strip_html(body_html), 2),
                })
        if since_days is not None:
            cutoff = datetime.now(timezone.utc) - timedelta(days=since_days)
            rows = [
                r for r in rows
                if r["date_utc"]
                and datetime.fromisoformat(r["date_utc"].replace("Z", "+00:00")) >= cutoff
            ]
        rows.sort(key=lambda r: r["date_utc"] or "", reverse=True)
        return rows

    key = "announcements" if since_days is None else f"announcements_{since_days}"
    return _cached(storage, user_id, key, fetch, max_age_minutes)
