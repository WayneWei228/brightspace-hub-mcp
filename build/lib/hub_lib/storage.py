"""Storage backends. Phase 1 ships FileStorage (single user, local files).

The interface is a duck-type shared with the future PostgresStorage:
    get_config(user_id) / get_cookies(user_id, service)
    get_cache(user_id, key) / set_cache(user_id, key, data)
FileStorage ignores user_id (one local user) but accepts it for parity.
"""
import json
import os
from datetime import datetime, timezone

SERVICES = ("learn", "piazza", "crowdmark")

DEFAULT_CONFIG = {
    "base_url": "https://learn.uwaterloo.ca",
    "timezone": "America/Toronto",
    "term_filter": None,
}


class FileStorage:
    """Layout-compatible with the local skill's ~/.brightspace-student-hub/."""

    def __init__(self, base_dir=None):
        self.base_dir = (
            base_dir
            or os.environ.get("BRIGHTSPACE_HUB_DIR")
            or os.path.join(os.path.expanduser("~"), ".brightspace-student-hub")
        )
        os.makedirs(self.base_dir, exist_ok=True)

    def _path(self, name):
        return os.path.join(self.base_dir, name)

    def get_config(self, user_id="default"):
        path = self._path("config.json")
        if os.path.exists(path):
            with open(path) as f:
                return {**DEFAULT_CONFIG, **json.load(f)}
        return dict(DEFAULT_CONFIG)

    def get_cookies(self, user_id, service):
        path = self._path(f"{service}_cookies.json")
        if not os.path.exists(path):
            return None
        with open(path) as f:
            return json.load(f)

    def get_cache(self, user_id, key):
        path = self._path(f"cache_{key}.json")
        if not os.path.exists(path):
            return None
        with open(path) as f:
            envelope = json.load(f)
        return envelope["data"], datetime.fromisoformat(envelope["fetched_at"])

    def set_cache(self, user_id, key, data):
        envelope = {
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        with open(self._path(f"cache_{key}.json"), "w") as f:
            json.dump(envelope, f, indent=2)
