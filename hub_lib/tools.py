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


# ── Weekly summary helpers (ported from weekly_summary.py) ───────────────────

def compute_week_window(tz):
    """(now_local, start_local, end_local): today 00:00 → Saturday 23:59:59 local.

    On a Saturday the window is just today — it does not spill into next week.
    """
    now_local = datetime.now(timezone.utc).astimezone(tz)
    start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    days_until_saturday = (5 - now_local.weekday()) % 7  # Mon=0 ... Sat=5
    end = start + timedelta(days=days_until_saturday, hours=23, minutes=59, seconds=59)
    return now_local, start, end


def _crowdmark_week_sections(client, term_filter, week_start_utc, week_end_utc, tz):
    """(pending, awaiting) rows for the weekly summary, from the assignments payload."""
    data = client.get_assignments()
    course_map, em_map = {}, {}
    for item in data.get("included", []):
        if item.get("type") == "courses":
            course_map[item["id"]] = item.get("attributes", {}).get("name", f"Course {item['id']}")
        elif item.get("type") == "exam-masters":
            attrs = item.get("attributes", {})
            em_map[item["id"]] = {
                "title": attrs.get("title", "Unknown"),
                "total_points": attrs.get("total-points", 0),
            }

    pending, awaiting = [], []
    for assignment in data.get("data", []):
        attrs = assignment.get("attributes", {})
        submitted_at = attrs.get("submitted-at")
        marks_sent_at = attrs.get("marks-sent-at")
        due_raw = attrs.get("due")

        em_rel = assignment.get("relationships", {}).get("exam-master", {}).get("data", {}) or {}
        em_info = em_map.get(em_rel.get("id", ""), {"title": "Unknown", "total_points": 0})
        course_rel = assignment.get("relationships", {}).get("course", {}).get("data", {}) or {}
        course_name = course_map.get(course_rel.get("id", ""), "Unknown")

        due_utc = None
        due_local_str = None
        if due_raw:
            due_utc = datetime.fromisoformat(due_raw.replace("Z", "+00:00"))
            due_local_str = due_utc.astimezone(tz).strftime("%a %b %d, %I:%M %p %Z")

        in_term = not term_filter or term_filter.lower() in course_name.lower()
        if submitted_at is not None and marks_sent_at is None and in_term:
            submitted_utc = datetime.fromisoformat(submitted_at.replace("Z", "+00:00"))
            awaiting.append({
                "course": course_name,
                "name": em_info["title"],
                "submitted": submitted_utc.astimezone(tz).strftime("%Y-%m-%d %I:%M %p %Z"),
                "max_points": em_info["total_points"],
                "due": due_local_str,
            })
        elif submitted_at is None and due_utc and week_start_utc <= due_utc <= week_end_utc:
            pending.append({
                "course": course_name,
                "name": em_info["title"],
                "due": due_local_str,
                "max_points": em_info["total_points"],
            })
    return pending, awaiting


def _piazza_instructor_unread(client, term_filter):
    """Courses that have unread posts containing an instructor answer."""
    networks = client.get_networks()
    if term_filter:
        networks = [n for n in networks if term_filter.lower() in n.get("term", "").lower()]
    courses = []
    for network in networks:
        course_label = (f"{network['course_number']} - {network['name']}"
                        if network["course_number"] else network["name"])
        feed_result = client.get_feed(network["nid"], limit=50)
        unread = [
            {"nr": item.get("nr"), "subject": item.get("subject", "No title"),
             "unseen_items": item.get("unseen_items", 0)}
            for item in feed_result.get("feed", [])
            if item.get("unseen_items", 0) > 0
            and any(event.get("n") == "i_answer" for event in item.get("log", []))
        ]
        if unread:
            courses.append({
                "nid": network["nid"],
                "course": course_label,
                "term": network["term"],
                "unread_instructor_posts": unread,
                "count": len(unread),
                "total_unseen": feed_result.get("unseen_items", 0),
            })
    return courses


# ── Tool 5: weekly summary ───────────────────────────────────────────────────

def get_weekly_summary(storage, user_id="default", max_age_minutes=DEFAULT_MAX_AGE_MINUTES,
                       _learn_client=None, _crowdmark_client=None, _piazza_client=None):
    def fetch():
        config = storage.get_config(user_id)
        tz = ZoneInfo(config.get("timezone") or "UTC")
        term_filter = config.get("term_filter")
        integrations = config.get("integrations", {})
        now_local, week_start, week_end = compute_week_window(tz)
        week_start_utc = week_start.astimezone(timezone.utc)
        week_end_utc = week_end.astimezone(timezone.utc)

        # Section 1: Learn deadlines (always)
        learn = _learn_client or _make_learn(storage, user_id, config)
        deadlines = []
        for course in learn.get_active_courses():
            for item in learn.get_quizzes(course["id"]) + learn.get_dropbox(course["id"]):
                end_utc = datetime.fromisoformat(item["end_date_utc"].replace("Z", "+00:00"))
                if week_start_utc <= end_utc <= week_end_utc:
                    deadlines.append({
                        "course": course["name"],
                        "name": item["name"],
                        "due_local": end_utc.astimezone(tz).strftime("%a %b %d, %I:%M %p %Z"),
                        "type": item["type"],
                        "_sort": end_utc.isoformat(),
                    })
        deadlines.sort(key=lambda d: d["_sort"])
        for d in deadlines:
            del d["_sort"]

        # Section 2: Crowdmark (optional)
        pending, awaiting, crowdmark_skipped = [], [], None
        if not integrations.get("crowdmark"):
            crowdmark_skipped = "integration disabled in config"
        elif _crowdmark_client is None and storage.get_cookies(user_id, "crowdmark") is None:
            crowdmark_skipped = "crowdmark cookies not found"
        else:
            try:
                cm = _crowdmark_client or _make_crowdmark(storage, user_id)
                pending, awaiting = _crowdmark_week_sections(
                    cm, term_filter, week_start_utc, week_end_utc, tz
                )
            except (AuthError, HubError) as e:
                crowdmark_skipped = f"fetch failed: {e}"

        # Section 3: Piazza (optional)
        piazza_unread_instructor, piazza_skipped = [], None
        if not integrations.get("piazza"):
            piazza_skipped = "integration disabled in config"
        elif _piazza_client is None and storage.get_cookies(user_id, "piazza") is None:
            piazza_skipped = "piazza cookies not found"
        else:
            try:
                pz = _piazza_client or _make_piazza(storage, user_id)
                piazza_unread_instructor = _piazza_instructor_unread(pz, term_filter)
            except (AuthError, HubError) as e:
                piazza_skipped = f"fetch failed: {e}"

        return {
            "week_window": {
                "start_local": week_start.strftime("%Y-%m-%d %H:%M %Z"),
                "end_local": week_end.strftime("%Y-%m-%d %H:%M %Z"),
            },
            "learn_deadlines_this_week": deadlines,
            "crowdmark_skipped": crowdmark_skipped,
            "crowdmark_not_submitted_this_week": pending,
            "crowdmark_awaiting_grade": awaiting,
            "piazza_skipped": piazza_skipped,
            "piazza_unread_instructor_answers": piazza_unread_instructor,
        }

    return _cached(storage, user_id, "weekly_summary", fetch, max_age_minutes)


# ── Tool 6: refresh now ──────────────────────────────────────────────────────

def refresh_now(storage, user_id="default", scope="all"):
    """Force live fetches (max_age_minutes=0). Errors are captured per target."""
    config = storage.get_config(user_id)
    integrations = config.get("integrations", {})
    refreshed, errors = [], {}

    def run(name, fn):
        try:
            fn()
            refreshed.append(name)
        except (AuthError, HubError) as e:
            errors[name] = str(e)

    if scope in ("all", "learn"):
        run("announcements", lambda: get_announcements(storage, user_id, max_age_minutes=0))
        run("deadlines", lambda: get_deadlines(storage, user_id, max_age_minutes=0))
    if scope in ("all", "piazza") and integrations.get("piazza"):
        run("piazza_unread", lambda: get_piazza_unread(storage, user_id, max_age_minutes=0))
    if scope in ("all", "crowdmark") and integrations.get("crowdmark"):
        run("grades", lambda: get_grades(storage, user_id, max_age_minutes=0))
    return {"refreshed": refreshed, "errors": errors}
