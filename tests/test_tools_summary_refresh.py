import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from hub_lib import tools
from hub_lib.learn import LearnClient
from hub_lib.storage import FileStorage

CONFIG = {"base_url": "https://learn.uwaterloo.ca", "timezone": "America/Toronto", "term_filter": None}


def test_compute_week_window_ends_saturday():
    tz = ZoneInfo("America/Toronto")
    now_local, start, end = tools.compute_week_window(tz)
    assert start.hour == 0 and start.minute == 0
    assert end.weekday() == 5  # Saturday
    assert end >= start


def test_weekly_summary_sections_skip_when_disabled(tmp_path, fake_session, fake_response):
    now = datetime.now(timezone.utc)
    due = (now + timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    storage = FileStorage(base_dir=str(tmp_path))  # no integrations configured
    learn = LearnClient([], CONFIG, session=fake_session({
        "myenrollments": fake_response(json_data={"Items": [{"OrgUnit": {"Id": 1, "Name": "ECE 380"}}]}),
        "/quizzes/": fake_response(json_data={"Objects": [{"Name": "Quiz 3", "DueDate": due}]}),
        "/dropbox/folders/": fake_response(json_data=[]),
    }))
    env = tools.get_weekly_summary(storage, _learn_client=learn)
    data = env["data"]
    assert [d["name"] for d in data["learn_deadlines_this_week"]] == ["Quiz 3"]
    assert data["crowdmark_skipped"] == "integration disabled in config"
    assert data["piazza_skipped"] == "integration disabled in config"


def test_weekly_summary_piazza_enabled_but_no_cookies(tmp_path, fake_session, fake_response):
    storage = FileStorage(base_dir=str(tmp_path))
    (tmp_path / "config.json").write_text(json.dumps({"integrations": {"piazza": True}}))
    learn = LearnClient([], CONFIG, session=fake_session({
        "myenrollments": fake_response(json_data={"Items": []}),
    }))
    env = tools.get_weekly_summary(storage, _learn_client=learn)
    assert env["data"]["piazza_skipped"] == "piazza cookies not found"


def test_refresh_now_scope_and_error_capture(tmp_path, monkeypatch):
    storage = FileStorage(base_dir=str(tmp_path))
    (tmp_path / "config.json").write_text(json.dumps({"integrations": {"piazza": True, "crowdmark": False}}))
    calls = []

    def fake_tool(name):
        def run(storage, user_id="default", max_age_minutes=60, **kw):
            calls.append((name, max_age_minutes))
            return {"data": [], "fetched_at": "", "age_minutes": 0, "from_cache": False}
        return run

    monkeypatch.setattr(tools, "get_announcements", fake_tool("announcements"))
    monkeypatch.setattr(tools, "get_deadlines", fake_tool("deadlines"))
    monkeypatch.setattr(tools, "get_piazza_unread", fake_tool("piazza_unread"))
    monkeypatch.setattr(tools, "get_grades", fake_tool("grades"))

    result = tools.refresh_now(storage, scope="all")
    names = [c[0] for c in calls]
    assert "announcements" in names and "deadlines" in names and "piazza_unread" in names
    assert "grades" not in names  # crowdmark integration disabled
    assert all(age == 0 for _, age in calls)  # forced live
    assert result["errors"] == {}


def test_refresh_now_records_auth_errors(tmp_path, monkeypatch):
    from hub_lib.errors import AuthError

    storage = FileStorage(base_dir=str(tmp_path))

    def boom(storage, user_id="default", max_age_minutes=60, **kw):
        raise AuthError("learn", "expired")

    monkeypatch.setattr(tools, "get_announcements", boom)
    monkeypatch.setattr(tools, "get_deadlines", boom)
    result = tools.refresh_now(storage, scope="learn")
    assert set(result["errors"]) == {"announcements", "deadlines"}
    assert result["refreshed"] == []
