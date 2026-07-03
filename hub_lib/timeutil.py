"""Timezone helpers (ported verbatim from hub_common.py)."""
from datetime import datetime
from zoneinfo import ZoneInfo


def utc_to_local(iso_str, tz_name):
    """Parse an ISO-8601 UTC string and convert to the named timezone."""
    if not iso_str:
        return None
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return dt.astimezone(ZoneInfo(tz_name))


def format_local(iso_str, tz_name, fmt="%Y-%m-%d %I:%M %p %Z"):
    dt = utc_to_local(iso_str, tz_name)
    return dt.strftime(fmt) if dt else None
