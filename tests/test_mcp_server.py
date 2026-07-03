import asyncio
import json

from hub_lib import mcp_server, tools


def test_all_six_tools_registered_with_schemas():
    listed = asyncio.run(mcp_server.mcp.list_tools())
    names = {t.name for t in listed}
    assert names == {"get_deadlines", "get_announcements", "get_grades",
                     "get_piazza_unread", "get_weekly_summary", "refresh_now"}
    deadlines = next(t for t in listed if t.name == "get_deadlines")
    assert "days" in deadlines.inputSchema["properties"]
    assert deadlines.description  # docstring became the tool description


def test_shape_announcements_truncates():
    env = {"data": [{"title": str(i)} for i in range(50)], "from_cache": True}
    shaped = mcp_server.shape_announcements(env, limit=20)
    assert len(shaped["data"]) == 20
    assert shaped["total_available"] == 50 and shaped["truncated"] is True


def test_shape_grades_compact_drops_evaluations():
    env = {"data": [{"assignment": "A1", "feedback": [{"text": "good"}],
                     "evaluations": [{"id": "e1"}]}]}
    shaped = mcp_server.shape_grades(env, compact=True)
    assert "evaluations" not in shaped["data"][0]
    assert shaped["data"][0]["feedback"]  # feedback kept


def test_run_wraps_auth_error_as_structured_payload(monkeypatch):
    from hub_lib.errors import AuthError

    def boom():
        raise AuthError("learn", "expired")

    payload = json.loads(mcp_server._run(boom))
    assert payload["error"] == "auth" and payload["service"] == "learn"
    assert "re-login" in payload["hint"]
