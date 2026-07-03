"""Brightspace (Learn) REST client. Ported from hub_common + fetch scripts."""
from .errors import AuthError, HubError


class LearnClient:
    def __init__(self, cookies, config, session=None):
        self.config = config
        self.base_url = config["base_url"]
        if session is None:
            import requests

            session = requests.Session()
            for c in cookies or []:
                session.cookies.set(c["name"], c["value"], domain=c.get("domain", ""))
        self.session = session

    def _get_json(self, url, context):
        """GET url; AuthError on 401/403 or non-JSON body; None on other non-200."""
        resp = self.session.get(url, timeout=30)
        if resp.status_code in (401, 403):
            raise AuthError("learn", f"{context} returned {resp.status_code}")
        if resp.status_code != 200:
            return None
        try:
            return resp.json()
        except ValueError:
            # A login redirect returns HTML, not JSON — treat as expired session.
            raise AuthError("learn", f"{context} returned a non-JSON response (login redirect)")

    def get_active_courses(self):
        """Current active enrollments. Never hardcode course IDs."""
        data = self._get_json(
            f"{self.base_url}/d2l/api/lp/1.26/enrollments/myenrollments/?orgUnitTypeId=3&isActive=1",
            "enrollments API",
        )
        if data is None:
            raise HubError("Failed to fetch enrollments (non-200)")
        items = data.get("Items", [])
        term = self.config.get("term_filter")
        if term:
            items = [i for i in items if term in i["OrgUnit"]["Name"]]
        return [{"id": i["OrgUnit"]["Id"], "name": i["OrgUnit"]["Name"]} for i in items]

    def _dated_items(self, data, default_name, item_type):
        if data is None:
            return []
        items = data.get("Objects", data) if isinstance(data, dict) else data
        results = []
        for item in items:
            # Prefer DueDate when present; EndDate is the hard close date.
            end_date = item.get("DueDate") or item.get("EndDate")
            if end_date:
                results.append(
                    {"name": item.get("Name", default_name), "end_date_utc": end_date, "type": item_type}
                )
        return results

    def get_quizzes(self, org_unit_id):
        data = self._get_json(
            f"{self.base_url}/d2l/api/le/1.53/{org_unit_id}/quizzes/?pageSize=100", "quizzes API"
        )
        return self._dated_items(data, "Unknown Quiz", "Quiz")

    def get_dropbox(self, org_unit_id):
        data = self._get_json(
            f"{self.base_url}/d2l/api/le/1.53/{org_unit_id}/dropbox/folders/", "dropbox API"
        )
        return self._dated_items(data, "Unknown Assignment", "Assignment")

    def get_announcements(self, org_unit_id):
        data = self._get_json(f"{self.base_url}/d2l/api/le/1.53/{org_unit_id}/news/", "news API")
        if data is None:
            return []
        if isinstance(data, list):
            return data
        return data.get("Items", data.get("items", []))
