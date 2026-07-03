import pytest

from hub_lib.errors import AuthError
from hub_lib.learn import LearnClient

CONFIG = {"base_url": "https://learn.uwaterloo.ca", "timezone": "America/Toronto", "term_filter": None}

ENROLLMENTS = {
    "Items": [
        {"OrgUnit": {"Id": 111, "Name": "ECE 380 (LEC 001)"}},
        {"OrgUnit": {"Id": 222, "Name": "MATH 135 Online"}},
    ]
}


def make_client(routes, config=CONFIG, fake_session=None):
    return LearnClient(cookies=[], config=config, session=fake_session(routes))


def test_get_active_courses(fake_session, fake_response):
    client = make_client({"myenrollments": fake_response(json_data=ENROLLMENTS)}, fake_session=fake_session)
    assert client.get_active_courses() == [
        {"id": 111, "name": "ECE 380 (LEC 001)"},
        {"id": 222, "name": "MATH 135 Online"},
    ]


def test_get_active_courses_applies_term_filter(fake_session, fake_response):
    cfg = {**CONFIG, "term_filter": "MATH"}
    client = make_client({"myenrollments": fake_response(json_data=ENROLLMENTS)}, config=cfg, fake_session=fake_session)
    assert client.get_active_courses() == [{"id": 222, "name": "MATH 135 Online"}]


def test_enrollments_401_raises_auth_error(fake_session, fake_response):
    client = make_client({"myenrollments": fake_response(status_code=401)}, fake_session=fake_session)
    with pytest.raises(AuthError) as exc:
        client.get_active_courses()
    assert exc.value.service == "learn"


def test_enrollments_html_redirect_raises_auth_error(fake_session, fake_response):
    client = make_client({"myenrollments": fake_response(text="<html>login</html>")}, fake_session=fake_session)
    with pytest.raises(AuthError):
        client.get_active_courses()


def test_get_quizzes_prefers_due_date_and_skips_undated(fake_session, fake_response):
    quizzes = {"Objects": [
        {"Name": "Quiz 1", "DueDate": "2026-07-05T03:59:00Z", "EndDate": "2026-07-06T03:59:00Z"},
        {"Name": "Quiz 2", "EndDate": "2026-07-08T03:59:00Z"},
        {"Name": "Survey", "DueDate": None, "EndDate": None},
    ]}
    client = make_client({"/quizzes/": fake_response(json_data=quizzes)}, fake_session=fake_session)
    result = client.get_quizzes(111)
    assert result == [
        {"name": "Quiz 1", "end_date_utc": "2026-07-05T03:59:00Z", "type": "Quiz"},
        {"name": "Quiz 2", "end_date_utc": "2026-07-08T03:59:00Z", "type": "Quiz"},
    ]


def test_get_dropbox_handles_list_payload_and_non_200(fake_session, fake_response):
    folders = [{"Name": "Lab 1", "DueDate": "2026-07-04T03:59:00Z"}]
    client = make_client({"/dropbox/folders/": fake_response(json_data=folders)}, fake_session=fake_session)
    assert client.get_dropbox(111) == [
        {"name": "Lab 1", "end_date_utc": "2026-07-04T03:59:00Z", "type": "Assignment"}
    ]
    client2 = make_client({"/dropbox/folders/": fake_response(status_code=404)}, fake_session=fake_session)
    assert client2.get_dropbox(111) == []


def test_course_level_403_returns_empty_not_auth_error(fake_session, fake_response):
    """A single course can 403 on dropbox/quizzes while the session is valid
    (seen live on Waterloo) — must not be treated as an expired session."""
    client = make_client({"/dropbox/folders/": fake_response(status_code=403)}, fake_session=fake_session)
    assert client.get_dropbox(111) == []
    client2 = make_client({"/quizzes/": fake_response(status_code=403)}, fake_session=fake_session)
    assert client2.get_quizzes(111) == []


def test_get_announcements_returns_items(fake_session, fake_response):
    news = {"Items": [{"Title": "Midterm room", "Body": {"Html": "<p>Hi</p>"}, "StartDate": "2026-07-01T12:00:00Z"}]}
    client = make_client({"/news/": fake_response(json_data=news)}, fake_session=fake_session)
    assert client.get_announcements(111)[0]["Title"] == "Midterm room"
