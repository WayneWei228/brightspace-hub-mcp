import json
from datetime import datetime, timedelta, timezone

from hub_lib import tools
from hub_lib.learn import LearnClient
from hub_lib.piazza import PiazzaClient
from hub_lib.storage import FileStorage

CONFIG = {"base_url": "https://learn.uwaterloo.ca", "timezone": "America/Toronto", "term_filter": None}


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_learn(fake_session, fake_response, quiz_due, dropbox_due):
    return LearnClient([], CONFIG, session=fake_session({
        "myenrollments": fake_response(json_data={"Items": [{"OrgUnit": {"Id": 1, "Name": "ECE 380"}}]}),
        "/quizzes/": fake_response(json_data={"Objects": [{"Name": "Quiz 3", "DueDate": quiz_due}]}),
        "/dropbox/folders/": fake_response(json_data=[{"Name": "Lab 2", "DueDate": dropbox_due}]),
    }))


def test_deduplicate_by_course_and_normalized_name():
    rows = [
        {"course": "ECE 380", "name": "Lab 2", "sort_key": "a"},
        {"course": "ECE 380", "name": "lab-2!", "sort_key": "b"},
        {"course": "MATH 135", "name": "Lab 2", "sort_key": "c"},
    ]
    assert len(tools.deduplicate(rows)) == 2


def test_get_deadlines_windows_and_sorts(tmp_path, fake_session, fake_response):
    now = datetime.now(timezone.utc)
    in_window = iso(now + timedelta(days=3))
    out_of_window = iso(now + timedelta(days=30))
    storage = FileStorage(base_dir=str(tmp_path))
    client = make_learn(fake_session, fake_response, quiz_due=out_of_window, dropbox_due=in_window)
    env = tools.get_deadlines(storage, days=14, _learn_client=client)
    rows = env["data"]
    assert [r["name"] for r in rows] == ["Lab 2"]  # quiz is outside the 14-day window
    assert rows[0]["type"] == "Assignment" and rows[0]["source"] == "Learn (assignment)"
    assert rows[0]["due_date_utc"] == in_window


def test_get_deadlines_includes_piazza_scan_when_enabled(tmp_path, fake_session, fake_response):
    now = datetime.now(timezone.utc)
    storage = FileStorage(base_dir=str(tmp_path))
    (tmp_path / "config.json").write_text(json.dumps({"integrations": {"piazza": True}}))

    learn = make_learn(fake_session, fake_response,
                       quiz_due=iso(now + timedelta(days=2)), dropbox_due=iso(now + timedelta(days=3)))

    csrf_page = '<meta name="csrf_token" content="tok">'
    recent_post_time = (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    feed = {"result": {"feed": [
        {"subject": "Lab 3 Release", "content_snipet": "its deadline is July 10 @ 11:59 pm",
         "modified": recent_post_time},
        {"subject": "Random chat", "content_snipet": "no keywords here", "modified": recent_post_time},
    ], "unseen_items": 0}, "error": None}
    status = {"result": {"networks": [
        {"id": "n1", "name": "ECE 380", "course_number": "ECE380", "term": "Spring 2026"},
    ]}, "error": None}

    responses = [fake_response(json_data=status), fake_response(json_data=feed)]

    class PiazzaFakeSession:
        def __init__(self):
            self.calls = []

        def get(self, url, **kw):
            self.calls.append(("GET", url))
            return fake_response(text=csrf_page)

        def post(self, url, **kw):
            self.calls.append(("POST", url))
            return responses.pop(0)

    piazza = PiazzaClient([{"name": "session_id", "value": "s", "domain": ".piazza.com"}],
                          session=PiazzaFakeSession())
    env = tools.get_deadlines(storage, days=14, _learn_client=learn, _piazza_client=piazza)
    names = [r["name"] for r in env["data"]]
    assert "Lab 3 Release" in names and "Random chat" not in names
    piazza_row = next(r for r in env["data"] if r["name"] == "Lab 3 Release")
    assert piazza_row["type"] == "Piazza Post"
    assert "(post time)" in piazza_row["due_date_local"]


def test_get_deadlines_skips_piazza_when_disabled(tmp_path, fake_session, fake_response):
    now = datetime.now(timezone.utc)
    storage = FileStorage(base_dir=str(tmp_path))  # default config: no integrations key
    learn = make_learn(fake_session, fake_response,
                       quiz_due=iso(now + timedelta(days=2)), dropbox_due=iso(now + timedelta(days=3)))
    env = tools.get_deadlines(storage, days=14, _learn_client=learn)
    assert all(r["type"] != "Piazza Post" for r in env["data"])
