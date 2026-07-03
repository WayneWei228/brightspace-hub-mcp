import pytest

from hub_lib.errors import AuthError, HubError
from hub_lib.piazza import PiazzaClient

COOKIES = [
    {"name": "session_id", "value": "abc", "domain": ".piazza.com"},
    {"name": "piazza_session", "value": "xyz", "domain": ".piazza.com"},
    {"name": "unrelated", "value": "1", "domain": "learn.uwaterloo.ca"},
]

CSRF_PAGE = '<html><meta name="csrf_token" content="tok123"></html>'


def make_client(routes, fake_session):
    return PiazzaClient(COOKIES, session=fake_session(routes))


def test_constructor_requires_session_id():
    with pytest.raises(AuthError):
        PiazzaClient([{"name": "other", "value": "x", "domain": ".piazza.com"}], session=object())


def test_constructor_filters_to_piazza_domain(fake_session):
    client = make_client({}, fake_session)
    assert client.cookie_dict == {"session_id": "abc", "piazza_session": "xyz"}


def test_api_scrapes_csrf_once_and_posts(fake_session, fake_response):
    routes = {
        "piazza.com/class": fake_response(text=CSRF_PAGE),
        "logic/api": fake_response(json_data={"result": {"ok": True}, "error": None}),
    }
    client = make_client(routes, fake_session)
    assert client.api("user.status", {})["result"] == {"ok": True}
    client.api("user.status", {})
    csrf_fetches = [c for c in client.session.calls if "class" in c[1]]
    assert len(csrf_fetches) == 1  # token cached per instance


def test_missing_csrf_token_raises_auth_error(fake_session, fake_response):
    client = make_client({"piazza.com/class": fake_response(text="<html>login page</html>")}, fake_session)
    with pytest.raises(AuthError):
        client.api("user.status", {})


def test_get_networks_parses_and_errors(fake_session, fake_response):
    status = {"result": {"networks": [
        {"id": "n1", "name": "ECE 380", "course_number": "ECE380", "term": "Spring 2026"},
        {"nid": "n2", "name": "No id field", "course_number": "", "term": ""},
    ]}, "error": None}
    routes = {
        "piazza.com/class": fake_response(text=CSRF_PAGE),
        "logic/api": fake_response(json_data=status),
    }
    client = make_client(routes, fake_session)
    nets = client.get_networks()
    assert nets[0] == {"nid": "n1", "name": "ECE 380", "course_number": "ECE380", "term": "Spring 2026"}
    assert nets[1]["nid"] == "n2"


def test_get_feed_returns_result_or_raises(fake_session, fake_response):
    ok = {"result": {"feed": [{"subject": "hi"}], "unseen_items": 3}, "error": None}
    client = make_client({
        "piazza.com/class": fake_response(text=CSRF_PAGE),
        "logic/api": fake_response(json_data=ok),
    }, fake_session)
    assert client.get_feed("n1")["unseen_items"] == 3

    bad = {"result": None, "error": "Please authenticate"}
    client2 = make_client({
        "piazza.com/class": fake_response(text=CSRF_PAGE),
        "logic/api": fake_response(json_data=bad),
    }, fake_session)
    with pytest.raises(HubError):
        client2.get_feed("n1")
