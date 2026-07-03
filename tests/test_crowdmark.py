import pytest

from hub_lib.crowdmark import CrowdmarkClient, build_grades, extract_evaluations, extract_feedback
from hub_lib.errors import AuthError

ASSIGNMENTS = {
    "data": [
        {
            "attributes": {
                "normalized-points": 0.9,
                "submitted-at": "2026-06-20T12:00:00Z",
                "marks-sent-at": "2026-06-25T12:00:00Z",
                "score-uuid": "uuid-graded",
            },
            "relationships": {"exam-master": {"data": {"id": "em1"}}},
        },
        {
            "attributes": {
                "normalized-points": 0,
                "submitted-at": "2026-06-28T12:00:00Z",
                "marks-sent-at": None,
                "score-uuid": None,
            },
            "relationships": {"exam-master": {"data": {"id": "em2"}}},
        },
    ],
    "included": [
        {"type": "exam-masters", "id": "em1",
         "attributes": {"title": "Assignment 1", "total-points": 20},
         "relationships": {"course": {"data": {"id": "c1"}}}},
        {"type": "exam-masters", "id": "em2",
         "attributes": {"title": "Assignment 2", "total-points": 10},
         "relationships": {"course": {"data": {"id": "c2"}}}},
        {"type": "courses", "id": "c1", "attributes": {"name": "ECE 380 - Spring 2026"}},
        {"type": "courses", "id": "c2", "attributes": {"name": "OLD 100 - Fall 2025"}},
    ],
}

RESULTS = {
    "included": [
        {"type": "annotations", "attributes": {"type": "CommentAnnotation", "metadata": {"text": "Nice proof"}, "points": "-1"}},
        {"type": "annotations", "attributes": {"type": "HighlightAnnotation", "metadata": {"text": "ignored"}}},
        {"type": "evaluations", "id": "ev1", "attributes": {"points": "9.5", "state": "complete"}},
    ]
}


def test_extract_feedback_only_comment_annotations():
    assert extract_feedback(RESULTS) == [{"text": "Nice proof", "points": -1.0}]
    assert extract_feedback(None) == []


def test_extract_evaluations_parses_points():
    assert extract_evaluations(RESULTS) == [{"id": "ev1", "points": 9.5, "state": "complete"}]


def test_get_assignments_401_raises_auth_error(fake_session, fake_response):
    client = CrowdmarkClient([], session=fake_session({"student/assignments": fake_response(status_code=401)}))
    with pytest.raises(AuthError) as exc:
        client.get_assignments()
    assert exc.value.service == "crowdmark"


def test_build_grades_scores_status_and_feedback(fake_session, fake_response):
    routes = {
        "student/assignments": fake_response(json_data=ASSIGNMENTS),
        "student/results/uuid-graded": fake_response(json_data=RESULTS),
    }
    client = CrowdmarkClient([], session=fake_session(routes))
    rows = build_grades(client, term_filter=None, tz_name="America/Toronto")
    assert len(rows) == 2
    graded = next(r for r in rows if r["assignment"] == "Assignment 1")
    assert graded["status"] == "Graded"
    assert graded["score"] == 18.0 and graded["max_score"] == 20.0 and graded["percentage"] == 90.0
    assert graded["feedback"] == [{"text": "Nice proof", "points": -1.0}]
    awaiting = next(r for r in rows if r["assignment"] == "Assignment 2")
    assert awaiting["status"] == "Submitted, awaiting grade"
    assert awaiting["score"] is None


def test_build_grades_term_filter(fake_session, fake_response):
    routes = {
        "student/assignments": fake_response(json_data=ASSIGNMENTS),
        "student/results/uuid-graded": fake_response(json_data=RESULTS),
    }
    client = CrowdmarkClient([], session=fake_session(routes))
    rows = build_grades(client, term_filter="Spring 2026", tz_name="America/Toronto")
    assert [r["course"] for r in rows] == ["ECE 380 - Spring 2026"]
