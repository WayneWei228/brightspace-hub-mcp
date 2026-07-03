"""Anthropic tool schemas for the 6 hub_lib tools + dispatcher."""
import json

from hub_lib import tools
from hub_lib.shaping import safe_result, shape_announcements, shape_grades

_BOOL_REFRESH = {"type": "boolean",
                 "description": "Force a live fetch instead of the ~60min cache. Use only when the user wants the very latest."}


def _schema(props):
    return {"type": "object", "properties": props, "additionalProperties": False}


TOOL_DEFS = [
    {
        "name": "get_deadlines",
        "description": ("Upcoming deadlines: Learn quizzes and assignments due in the next `days` days, "
                        "plus recent Piazza posts mentioning deadlines (their timestamp is the POST time, "
                        "not the due date — read the actual deadline from the post name)."),
        "input_schema": _schema({
            "days": {"type": "integer", "description": "Lookahead window in days (default 14)."},
            "force_refresh": _BOOL_REFRESH,
        }),
    },
    {
        "name": "get_announcements",
        "description": ("Latest course announcements across all active courses, newest first. Returns at most "
                        "`limit` rows — check total_available/truncated."),
        "input_schema": _schema({
            "limit": {"type": "integer", "description": "Max rows to return (default 20)."},
            "since_days": {"type": "integer", "description": "Only announcements from the last N days (default 14)."},
            "force_refresh": _BOOL_REFRESH,
        }),
    },
    {
        "name": "get_grades",
        "description": ("Crowdmark grades for all assignments: score, percentage, status (Graded / Submitted "
                        "awaiting grade / Not submitted) and instructor feedback comments."),
        "input_schema": _schema({"force_refresh": _BOOL_REFRESH}),
    },
    {
        "name": "get_piazza_unread",
        "description": ("Unread post counts for every enrolled Piazza course. unread=null with an error string "
                        "means that course could not be checked."),
        "input_schema": _schema({"force_refresh": _BOOL_REFRESH}),
    },
    {
        "name": "get_weekly_summary",
        "description": ("Cross-platform digest for this week (today through Saturday): Learn deadlines, Crowdmark "
                        "items not submitted / awaiting grade, Piazza posts with unread instructor answers. "
                        "*_skipped fields explain missing sections."),
        "input_schema": _schema({"force_refresh": _BOOL_REFRESH}),
    },
    {
        "name": "refresh_now",
        "description": "Force a live re-fetch of cached data. Prefer cached reads unless the user explicitly asks.",
        "input_schema": _schema({
            "scope": {"type": "string", "enum": ["all", "learn", "piazza", "crowdmark"],
                      "description": "Which service to refresh (default all)."},
        }),
    },
]


def _age(args):
    return 0 if args.get("force_refresh") else tools.DEFAULT_MAX_AGE_MINUTES


def _deadlines(storage, args):
    return tools.get_deadlines(storage, days=args.get("days", 14), max_age_minutes=_age(args))


def _announcements(storage, args):
    env = tools.get_announcements(storage, since_days=args.get("since_days", 14),
                                  max_age_minutes=_age(args))
    return shape_announcements(env, args.get("limit", 20))


def _grades(storage, args):
    return shape_grades(tools.get_grades(storage, max_age_minutes=_age(args)), compact=True)


def _piazza_unread(storage, args):
    return tools.get_piazza_unread(storage, max_age_minutes=_age(args))


def _summary(storage, args):
    return tools.get_weekly_summary(storage, max_age_minutes=_age(args))


def _refresh(storage, args):
    return tools.refresh_now(storage, scope=args.get("scope", "all"))


_DISPATCH = {
    "get_deadlines": _deadlines,
    "get_announcements": _announcements,
    "get_grades": _grades,
    "get_piazza_unread": _piazza_unread,
    "get_weekly_summary": _summary,
    "refresh_now": _refresh,
}


def execute_tool(storage, name, args):
    """Run one tool call; always returns a JSON string the model can read."""
    handler = _DISPATCH.get(name)
    if handler is None:
        payload = {"error": "unknown_tool", "message": f"No tool named {name!r}"}
    else:
        payload = safe_result(lambda: handler(storage, dict(args or {})))
    return json.dumps(payload, ensure_ascii=False, default=str)
