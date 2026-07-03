"""Crowdmark grades client + parsing. Ported from fetch_crowdmark_grades.py."""
from .errors import AuthError
from .timeutil import format_local

BASE_URL = "https://app.crowdmark.com"

_STATUS_ORDER = {"Graded": 0, "Submitted, awaiting grade": 1, "Not submitted": 2}


class CrowdmarkClient:
    def __init__(self, cookies, session=None):
        if session is None:
            import requests

            session = requests.Session()
            for c in cookies or []:
                session.cookies.set(c["name"], c["value"], domain=c.get("domain", ""))
            session.headers.update({
                "Accept": "application/vnd.api+json",
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            })
        self.session = session

    def get_assignments(self):
        resp = self.session.get(f"{BASE_URL}/api/v2/student/assignments?include=course,exam-master", timeout=30)
        if resp.status_code in (401, 403):
            raise AuthError("crowdmark", f"assignments API returned {resp.status_code}")
        resp.raise_for_status()
        return resp.json()

    def get_results(self, score_uuid):
        """Per-question grades and instructor feedback via v1 API."""
        resp = self.session.get(f"{BASE_URL}/api/v1/student/results/{score_uuid}", timeout=30)
        if resp.status_code != 200:
            return None
        return resp.json()


def _to_float(value, default=None):
    if value is None:
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def extract_feedback(results_data):
    """CommentAnnotation feedback from the JSON:API included array."""
    if results_data is None:
        return []
    feedback = []
    for item in results_data.get("included", []):
        if item.get("type") == "annotations":
            attrs = item.get("attributes", {})
            if attrs.get("type") == "CommentAnnotation":
                text = attrs.get("metadata", {}).get("text", "").strip()
                if text:
                    feedback.append({"text": text, "points": _to_float(attrs.get("points"))})
    return feedback


def extract_evaluations(results_data):
    """Per-question evaluation points from the JSON:API included array."""
    if results_data is None:
        return []
    evals = []
    for item in results_data.get("included", []):
        if item.get("type") == "evaluations":
            attrs = item.get("attributes", {})
            evals.append({
                "id": item["id"],
                "points": _to_float(attrs.get("points")),
                "state": attrs.get("state", ""),
            })
    return evals


def build_grades(client, term_filter, tz_name, include_feedback=True):
    """Assignment rows with scores, status, and (for graded ones) feedback."""
    data = client.get_assignments()
    em_map, course_map = {}, {}
    for item in data.get("included", []):
        if item.get("type") == "exam-masters":
            em_map[item["id"]] = item
        elif item.get("type") == "courses":
            course_map[item["id"]] = item

    results = []
    for a in data.get("data", []):
        em_id = a["relationships"]["exam-master"]["data"]["id"]
        em = em_map.get(em_id, {})
        em_attrs = em.get("attributes", {})
        em_course_data = em.get("relationships", {}).get("course", {}).get("data", {}) or {}
        course_id = em_course_data.get("id") if isinstance(em_course_data, dict) else None
        course_name = course_map.get(course_id, {}).get("attributes", {}).get("name", "Unknown")
        if term_filter and term_filter.lower() not in course_name.lower():
            continue

        total_pts = _to_float(em_attrs.get("total-points"), 0.0)
        a_attrs = a.get("attributes", {})
        norm_pts = _to_float(a_attrs.get("normalized-points"), 0.0)
        submitted_at = a_attrs.get("submitted-at")
        marks_sent_at = a_attrs.get("marks-sent-at")
        score_uuid = a_attrs.get("score-uuid")

        if total_pts > 0 and marks_sent_at is not None:
            score = round(norm_pts * total_pts, 2)
            percentage = round(norm_pts * 100, 1)
        else:
            score = None
            percentage = None

        if submitted_at is None:
            status = "Not submitted"
        elif marks_sent_at is None:
            status = "Submitted, awaiting grade"
        else:
            status = "Graded"

        feedback, evaluations = [], []
        if status == "Graded" and score_uuid and include_feedback:
            results_data = client.get_results(score_uuid)
            feedback = extract_feedback(results_data)
            evaluations = extract_evaluations(results_data)

        results.append({
            "course": course_name,
            "assignment": em_attrs.get("title", "Unknown"),
            "score": score,
            "max_score": total_pts,
            "percentage": percentage,
            "status": status,
            "submitted_at": format_local(submitted_at, tz_name),
            "marks_sent_at": format_local(marks_sent_at, tz_name),
            "feedback": feedback,
            "evaluations": evaluations,
        })

    results.sort(key=lambda r: (r["course"], _STATUS_ORDER.get(r["status"], 3), r["assignment"].lower()))
    return results
