import json

from hub_bot import tools_bridge
from hub_lib.storage import FileStorage

ENVELOPE = {"data": [], "fetched_at": "t", "age_minutes": 0, "from_cache": False}


def test_tool_defs_cover_all_six_and_match_dispatcher():
    names = {t["name"] for t in tools_bridge.TOOL_DEFS}
    assert names == {"get_deadlines", "get_announcements", "get_grades",
                     "get_piazza_unread", "get_weekly_summary", "refresh_now"}
    for t in tools_bridge.TOOL_DEFS:
        assert t["description"]
        assert t["input_schema"]["additionalProperties"] is False
        assert t["name"] in tools_bridge._DISPATCH


def test_execute_tool_dispatches_with_args(tmp_path, monkeypatch):
    calls = {}

    def fake_deadlines(storage, user_id="default", days=14, max_age_minutes=60, **kw):
        calls["days"] = days
        calls["max_age"] = max_age_minutes
        return dict(ENVELOPE)

    monkeypatch.setattr(tools_bridge.tools, "get_deadlines", fake_deadlines)
    storage = FileStorage(base_dir=str(tmp_path))
    out = json.loads(tools_bridge.execute_tool(storage, "get_deadlines",
                                               {"days": 7, "force_refresh": True}))
    assert calls == {"days": 7, "max_age": 0}
    assert out["from_cache"] is False


def test_execute_tool_wraps_auth_error(tmp_path, monkeypatch):
    from hub_lib.errors import AuthError

    def boom(storage, user_id="default", max_age_minutes=60, **kw):
        raise AuthError("crowdmark", "401")

    monkeypatch.setattr(tools_bridge.tools, "get_grades", boom)
    storage = FileStorage(base_dir=str(tmp_path))
    out = json.loads(tools_bridge.execute_tool(storage, "get_grades", {}))
    assert out["error"] == "auth" and out["service"] == "crowdmark"


def test_execute_tool_unknown_name(tmp_path):
    storage = FileStorage(base_dir=str(tmp_path))
    out = json.loads(tools_bridge.execute_tool(storage, "get_pizza", {}))
    assert out["error"] == "unknown_tool"
