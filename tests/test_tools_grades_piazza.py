import pytest

from hub_lib import tools
from hub_lib.crowdmark import CrowdmarkClient
from hub_lib.errors import AuthError, HubError
from hub_lib.storage import FileStorage


def test_get_grades_uses_build_grades_and_caches(tmp_path, fake_session, fake_response):
    assignments = {
        "data": [{
            "attributes": {"normalized-points": 1.0, "submitted-at": "2026-06-20T12:00:00Z",
                           "marks-sent-at": "2026-06-25T12:00:00Z", "score-uuid": None},
            "relationships": {"exam-master": {"data": {"id": "em1"}}},
        }],
        "included": [
            {"type": "exam-masters", "id": "em1",
             "attributes": {"title": "Quiz 1", "total-points": 10},
             "relationships": {"course": {"data": {"id": "c1"}}}},
            {"type": "courses", "id": "c1", "attributes": {"name": "ECE 380"}},
        ],
    }
    storage = FileStorage(base_dir=str(tmp_path))
    client = CrowdmarkClient([], session=fake_session({"student/assignments": fake_response(json_data=assignments)}))
    env = tools.get_grades(storage, _client=client)
    assert env["data"][0]["assignment"] == "Quiz 1" and env["data"][0]["score"] == 10.0
    assert tools.get_grades(storage)["from_cache"] is True


def test_get_grades_no_cookies_raises_auth_error(tmp_path):
    storage = FileStorage(base_dir=str(tmp_path))
    with pytest.raises(AuthError) as exc:
        tools.get_grades(storage)
    assert exc.value.service == "crowdmark"


class FakePiazzaClient:
    """Stands in for PiazzaClient in unread tests (duck-typed)."""

    def __init__(self, networks, feeds):
        self.networks = networks
        self.feeds = feeds  # nid -> result dict or HubError

    def get_networks(self):
        return self.networks

    def get_feed(self, nid, limit=50):
        result = self.feeds[nid]
        if isinstance(result, HubError):
            raise result
        return result


def test_get_piazza_unread_counts_and_per_network_errors(tmp_path):
    storage = FileStorage(base_dir=str(tmp_path))
    client = FakePiazzaClient(
        networks=[
            {"nid": "n1", "name": "ECE 380", "course_number": "ECE380", "term": "Spring 2026"},
            {"nid": "n2", "name": "MATH 135", "course_number": "MATH135", "term": "Spring 2026"},
        ],
        feeds={"n1": {"unseen_items": 4}, "n2": HubError("boom")},
    )
    env = tools.get_piazza_unread(storage, _client=client)
    by_nid = {r["nid"]: r for r in env["data"]}
    assert by_nid["n1"]["unread"] == 4 and by_nid["n1"]["error"] is None
    assert by_nid["n2"]["unread"] is None and "boom" in by_nid["n2"]["error"]
