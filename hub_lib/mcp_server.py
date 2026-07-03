"""MCP server exposing the 6 hub_lib tools to any MCP client.

Register with Claude Code:

    claude mcp add brightspace-hub -- \
        /path/to/brightspace-hub-cloud/.venv/bin/python -m hub_lib.mcp_server

Uses the same state dir as the local skill ($BRIGHTSPACE_HUB_DIR or
~/.brightspace-student-hub), so cookies exported by the skill's login flow
work as-is. Auth failures come back as structured {"error": "auth", ...}
payloads so the model can tell the user to re-login instead of guessing.
"""
import json

from mcp.server.fastmcp import FastMCP

from . import tools
from .errors import AuthError, HubError
from .storage import FileStorage

mcp = FastMCP("brightspace-hub")
_storage = FileStorage()


def _age(force_refresh):
    return 0 if force_refresh else tools.DEFAULT_MAX_AGE_MINUTES


def _run(fn):
    try:
        return json.dumps(fn(), ensure_ascii=False, indent=1, default=str)
    except AuthError as e:
        return json.dumps({
            "error": "auth",
            "service": e.service,
            "message": str(e),
            "hint": ("Session cookies are missing or expired. The user must re-login via the "
                     "brightspace-student-hub skill's login flow and re-export cookies."),
        })
    except HubError as e:
        return json.dumps({"error": "hub", "message": str(e)})


def shape_announcements(envelope, limit):
    """Cap rows for LLM consumption; a full term is ~230 rows / 96KB."""
    total = len(envelope["data"])
    envelope["data"] = envelope["data"][:limit]
    envelope["total_available"] = total
    envelope["truncated"] = total > limit
    return envelope


def shape_grades(envelope, compact):
    """compact drops per-question evaluation rows but keeps instructor feedback."""
    if compact:
        for row in envelope["data"]:
            row.pop("evaluations", None)
    return envelope


@mcp.tool()
def get_deadlines(days: int = 14, force_refresh: bool = False) -> str:
    """Upcoming deadlines in the next `days` days: Learn quizzes and assignments
    plus recent Piazza posts that mention a deadline (their timestamp is the
    post time, not the due date — read the actual deadline from the post name).
    Data is cached ~60 min; set force_refresh=true only if the user asks for
    the very latest."""
    return _run(lambda: tools.get_deadlines(_storage, days=days, max_age_minutes=_age(force_refresh)))


@mcp.tool()
def get_announcements(limit: int = 20, since_days: int = 14, force_refresh: bool = False) -> str:
    """Latest course announcements across all active courses, newest first.
    Returns at most `limit` rows (check `total_available`/`truncated`); use
    since_days to widen or narrow the window."""
    def go():
        env = tools.get_announcements(_storage, since_days=since_days,
                                      max_age_minutes=_age(force_refresh))
        return shape_announcements(env, limit)
    return _run(go)


@mcp.tool()
def get_grades(compact: bool = True, force_refresh: bool = False) -> str:
    """Crowdmark grades for all assignments: score, percentage, status
    (Graded / Submitted awaiting grade / Not submitted) and instructor
    feedback comments. compact=false additionally includes per-question
    evaluation rows (verbose)."""
    def go():
        env = tools.get_grades(_storage, max_age_minutes=_age(force_refresh))
        return shape_grades(env, compact)
    return _run(go)


@mcp.tool()
def get_piazza_unread(force_refresh: bool = False) -> str:
    """Unread post counts for every enrolled Piazza course (unread=null with an
    error string means that course could not be checked)."""
    return _run(lambda: tools.get_piazza_unread(_storage, max_age_minutes=_age(force_refresh)))


@mcp.tool()
def get_weekly_summary(force_refresh: bool = False) -> str:
    """Cross-platform digest for this week (today through Saturday): Learn
    deadlines, Crowdmark items not yet submitted / awaiting grade, and Piazza
    posts with unread instructor answers. Sections may be skipped — the
    *_skipped fields say why."""
    return _run(lambda: tools.get_weekly_summary(_storage, max_age_minutes=_age(force_refresh)))


@mcp.tool()
def refresh_now(scope: str = "all") -> str:
    """Force a live re-fetch and cache update. scope: all | learn | piazza |
    crowdmark. Use when the user explicitly wants up-to-the-minute data;
    otherwise prefer the cached reads."""
    return _run(lambda: tools.refresh_now(_storage, scope=scope))


def main():
    mcp.run()


if __name__ == "__main__":
    main()
