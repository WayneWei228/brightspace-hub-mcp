from hub_lib import tools
from hub_lib.learn import LearnClient
from hub_lib.storage import FileStorage

CONFIG = {"base_url": "https://learn.uwaterloo.ca", "timezone": "America/Toronto", "term_filter": None}

ENROLLMENTS = {"Items": [{"OrgUnit": {"Id": 111, "Name": "ECE 380"}}]}
NEWS = {"Items": [
    {"Title": "Midterm location", "Body": {"Html": "<p>Room <b>E7 4053</b>. Bring ID.</p>"},
     "StartDate": "2026-07-01T12:00:00Z"},
    {"Title": "Old post", "Body": {"Html": "<p>Ancient news.</p>"}, "StartDate": "2026-05-01T12:00:00Z"},
]}


def make_learn(fake_session, fake_response):
    return LearnClient([], CONFIG, session=fake_session({
        "myenrollments": fake_response(json_data=ENROLLMENTS),
        "/news/": fake_response(json_data=NEWS),
    }))


def test_strip_html_and_first_sentences():
    assert tools.strip_html("<p>Room <b>E7</b>. Bring ID.</p>") == "Room  E7 . Bring ID."
    assert tools.first_sentences("One. Two. Three.", 2) == "One. Two."


def test_get_announcements_fetches_formats_and_caches(tmp_path, fake_session, fake_response):
    storage = FileStorage(base_dir=str(tmp_path))
    env = tools.get_announcements(storage, _client=make_learn(fake_session, fake_response))
    assert env["from_cache"] is False and env["age_minutes"] == 0
    rows = env["data"]
    assert rows[0]["title"] == "Midterm location"  # sorted newest first
    assert rows[0]["course"] == "ECE 380"
    assert "E7" in rows[0]["preview"]
    assert rows[0]["date_local"].startswith("2026-07-01")

    # Second call within TTL: served from cache, no client needed at all.
    env2 = tools.get_announcements(storage)
    assert env2["from_cache"] is True
    assert env2["data"] == rows


def test_get_announcements_max_age_zero_forces_live(tmp_path, fake_session, fake_response):
    storage = FileStorage(base_dir=str(tmp_path))
    tools.get_announcements(storage, _client=make_learn(fake_session, fake_response))
    client2 = make_learn(fake_session, fake_response)
    env = tools.get_announcements(storage, max_age_minutes=0, _client=client2)
    assert env["from_cache"] is False
    assert any("myenrollments" in url for _, url in client2.session.calls)


def test_get_announcements_since_days_filters(tmp_path, fake_session, fake_response):
    storage = FileStorage(base_dir=str(tmp_path))
    env = tools.get_announcements(storage, since_days=30, _client=make_learn(fake_session, fake_response))
    titles = [r["title"] for r in env["data"]]
    assert "Old post" not in titles  # 2026-05-01 is >30 days before today
