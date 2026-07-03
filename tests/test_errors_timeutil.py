from hub_lib.errors import AuthError, HubError
from hub_lib.timeutil import format_local, utc_to_local


def test_auth_error_carries_service_and_is_hub_error():
    e = AuthError("piazza", "session expired")
    assert e.service == "piazza"
    assert "piazza" in str(e) and "session expired" in str(e)
    assert isinstance(e, HubError)


def test_utc_to_local_converts_timezone():
    dt = utc_to_local("2026-07-03T16:00:00Z", "America/Toronto")
    assert dt.hour == 12  # EDT is UTC-4 in July
    assert utc_to_local(None, "America/Toronto") is None


def test_format_local_renders_string():
    s = format_local("2026-07-03T16:00:00Z", "America/Toronto")
    assert s.startswith("2026-07-03 12:00 PM")
    assert format_local("", "America/Toronto") is None
