"""Piazza RPC client. CSRF-Token rules ported from hub_common.piazza_api:
every /logic/api call needs the token scraped from piazza.com/class
(<meta name="csrf_token">) — session_id as CSRF causes "Please authenticate".
"""
import re

from .errors import AuthError, HubError

PIAZZA_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/149.0.0.0 Safari/537.36"
)


class PiazzaClient:
    def __init__(self, cookies, session=None):
        self.cookie_dict = {
            c["name"]: c["value"] for c in cookies or [] if "piazza.com" in c.get("domain", "")
        }
        if "session_id" not in self.cookie_dict:
            raise AuthError("piazza", "No session_id cookie found — re-login via the Learn LTI link")
        if session is None:
            import requests

            session = requests.Session()
        self.session = session
        self._csrf = None

    def _get_csrf(self):
        if self._csrf:
            return self._csrf
        resp = self.session.get(
            "https://piazza.com/class",
            cookies=self.cookie_dict,
            headers={"User-Agent": PIAZZA_UA},
            timeout=30,
        )
        m = re.search(r'<meta\s+name="csrf_token"\s+content="([^"]+)"', resp.text)
        if not m:
            raise AuthError(
                "piazza",
                "csrf_token not found on piazza.com — session expired; re-login via LTI and re-export",
            )
        self._csrf = m.group(1)
        return self._csrf

    def api(self, method, params, timeout=30):
        resp = self.session.post(
            f"https://piazza.com/logic/api?method={method}",
            json={"method": method, "params": params},
            headers={
                "Content-Type": "application/json; charset=UTF-8",
                "Referer": "https://piazza.com/",
                "CSRF-Token": self._get_csrf(),
                "X-Requested-With": "XMLHttpRequest",
                "User-Agent": PIAZZA_UA,
            },
            cookies=self.cookie_dict,
            timeout=timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def get_networks(self):
        """All enrolled networks via user.status (JWT nids is unreliable)."""
        resp = self.api("user.status", {})
        if resp.get("error"):
            raise AuthError("piazza", f"user.status error: {resp['error']}")
        networks = resp.get("result", {}).get("networks", [])
        result = []
        for n in networks:
            nid = n.get("id") or n.get("nid") or n.get("_id")
            if nid:
                result.append({
                    "nid": nid,
                    "name": n.get("name", "Unknown"),
                    "course_number": n.get("course_number", ""),
                    "term": n.get("term", ""),
                })
        return result

    def get_feed(self, nid, limit=50):
        """Feed result for a network: {"feed": [...], "unseen_items": N, ...}."""
        resp = self.api("network.get_my_feed", {"nid": nid, "limit": limit, "offset": 0})
        if resp.get("error"):
            raise HubError(f"Piazza get_my_feed({nid}) error: {resp['error']}")
        return resp.get("result") or {}
