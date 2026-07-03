from hub_lib import shaping
from hub_lib.errors import AuthError, HubError


def test_safe_result_passthrough_and_errors():
    assert shaping.safe_result(lambda: {"ok": 1}) == {"ok": 1}

    def auth():
        raise AuthError("learn", "expired")

    payload = shaping.safe_result(auth)
    assert payload["error"] == "auth" and payload["service"] == "learn"
    assert "re-login" in payload["hint"]

    def hub():
        raise HubError("boom")

    assert shaping.safe_result(hub) == {"error": "hub", "message": "boom"}


def test_shapes_still_importable_from_mcp_server():
    from hub_lib import mcp_server

    env = {"data": [{"t": i} for i in range(30)]}
    assert mcp_server.shape_announcements(env, 10)["truncated"] is True
    assert shaping.shape_grades({"data": [{"evaluations": [1], "feedback": []}]}, True)["data"][0].get("evaluations") is None
