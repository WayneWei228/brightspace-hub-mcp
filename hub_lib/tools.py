"""The 6 tool functions. Every tool returns a freshness envelope:

    {"data": ..., "fetched_at": "<iso>", "age_minutes": N, "from_cache": bool}

Tools are cache-first (per-user cache via the storage backend); pass
max_age_minutes=0 to force a live fetch. `_client` kwargs are test seams.
"""
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from .crowdmark import CrowdmarkClient, build_grades
from .errors import AuthError, HubError
from .learn import LearnClient
from .piazza import PiazzaClient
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


# ── Piazza deadline scan helpers (ported from fetch_deadlines.py) ────────────

# Keywords that suggest a Piazza post mentions a deadline
DEADLINE_KEYWORDS = re.compile(
    r"\bdue\b|\bdeadline\b|\bsubmit\b|\bsubmission\b|\bdue date\b|\bsubmit by\b",
    re.IGNORECASE,
)


def _make_piazza(storage, user_id):
    cookies = storage.get_cookies(user_id, "piazza")
    if cookies is None:
        raise AuthError("piazza", "no cookies stored — log in via the Learn LTI link and export")
    return PiazzaClient(cookies)


def _norm(s):
    """Lowercase and strip non-alphanumeric chars for fuzzy comparison."""
    return re.sub(r"[^a-z0-9]", "", s.lower())


def deduplicate(deadlines):
    """Remove near-duplicate entries sharing the same course + normalised name."""
    seen = set()
    unique = []
    for d in deadlines:
        key = (_norm(d.get("course", "")), _norm(d.get("name", "")))
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def _piazza_deadline_scan(client, config, tz_name, recent_days):
    """Recent feed posts whose title/snippet mention deadline keywords.

    The timestamp is the POST time, not a parsed due date — callers read the
    actual deadline from the post text (labelled "(post time)").
    """
    networks = client.get_networks()
    term_filter = config.get("term_filter")
    if term_filter:
        networks = [n for n in networks if term_filter.lower() in n.get("term", "").lower()]

    recent_cutoff = datetime.now(timezone.utc) - timedelta(days=recent_days)
    results = []
    for network in networks:
        course_name = network["course_number"] or network["name"] or network["nid"]
        feed = client.get_feed(network["nid"], limit=50)
        for post in feed.get("feed", []):
            subject = post.get("subject", "")
            # "content_snipet" is Piazza's spelling of the body preview.
            snippet = post.get("content_snipet") or post.get("content_snippet") or ""
            if not DEADLINE_KEYWORDS.search(f"{subject}\n{snippet}"):
                continue
            post_time = post.get("modified") or post.get("updated") or ""
            try:
                post_dt = datetime.fromisoformat(post_time.replace("Z", "+00:00"))
            except ValueError:
                continue
            if post_dt < recent_cutoff:
                continue
            local_time = post_dt.astimezone(ZoneInfo(tz_name))
            results.append({
                "course": course_name,
                "name": subject,
                "due_date_local": local_time.strftime("%Y-%m-%d %I:%M %p %Z") + " (post time)",
                "due_date_utc": post_time,
                "type": "Piazza Post",
                "source": f"Piazza ({subject[:60]})",
                "sort_key": post_dt.isoformat(),
            })
    return results


# ── Tool 2: deadlines ────────────────────────────────────────────────────────

def get_deadlines(storage, user_id="default", days=14, max_age_minutes=DEFAULT_MAX_AGE_MINUTES,
                  _learn_client=None, _piazza_client=None):
    def fetch():
        config = storage.get_config(user_id)
        tz_name = config.get("timezone") or "UTC"
        client = _learn_client or _make_learn(storage, user_id, config)
        now_utc = datetime.now(timezone.utc)
        cutoff_utc = now_utc + timedelta(days=days)

        rows = []
        for course in client.get_active_courses():
            for item in client.get_quizzes(course["id"]) + client.get_dropbox(course["id"]):
                dt = datetime.fromisoformat(item["end_date_utc"].replace("Z", "+00:00"))
                if now_utc <= dt <= cutoff_utc:
                    rows.append({
                        "course": course["name"],
                        "name": item["name"],
                        "due_date_local": dt.astimezone(ZoneInfo(tz_name)).strftime("%Y-%m-%d %I:%M %p %Z"),
                        "due_date_utc": item["end_date_utc"],
                        "type": item["type"],
                        "source": f"Learn ({item['type'].lower()})",
                        "sort_key": dt.isoformat(),
                    })

        piazza_enabled = config.get("integrations", {}).get("piazza")
        piazza_available = _piazza_client is not None or storage.get_cookies(user_id, "piazza") is not None
        if piazza_enabled and piazza_available:
            piazza = _piazza_client or _make_piazza(storage, user_id)
            rows.extend(_piazza_deadline_scan(piazza, config, tz_name, recent_days=days))

        rows = deduplicate(rows)
        rows.sort(key=lambda x: x["sort_key"])
        return rows

    return _cached(storage, user_id, f"deadlines_{days}", fetch, max_age_minutes)


def _make_crowdmark(storage, user_id):
    cookies = storage.get_cookies(user_id, "crowdmark")
    if cookies is None:
        raise AuthError("crowdmark", "no cookies stored — sign in with LEARN and export")
    return CrowdmarkClient(cookies)


# ── Tool 3: grades ───────────────────────────────────────────────────────────

def get_grades(storage, user_id="default", max_age_minutes=DEFAULT_MAX_AGE_MINUTES, _client=None):
    def fetch():
        config = storage.get_config(user_id)
        client = _client or _make_crowdmark(storage, user_id)
        return build_grades(client, config.get("term_filter"), config.get("timezone") or "UTC")

    return _cached(storage, user_id, "grades", fetch, max_age_minutes)


# ── Tool 4: piazza unread ────────────────────────────────────────────────────

def get_piazza_unread(storage, user_id="default", max_age_minutes=DEFAULT_MAX_AGE_MINUTES, _client=None):
    def fetch():
        client = _client or _make_piazza(storage, user_id)
        results = []
        for n in client.get_networks():
            entry = {
                "nid": n["nid"],
                "course_number": n["course_number"],
                "name": n["name"],
                "term": n["term"],
                "unread": None,
                "error": None,
            }
            try:
                # unseen_items is the authoritative server-side unread counter.
                entry["unread"] = client.get_feed(n["nid"], limit=1).get("unseen_items", 0)
            except HubError as e:
                entry["error"] = str(e)
            results.append(entry)
        return results

    return _cached(storage, user_id, "piazza_unread", fetch, max_age_minutes)
