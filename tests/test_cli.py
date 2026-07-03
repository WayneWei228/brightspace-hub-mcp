import json

from hub_lib import cli, tools


def test_cli_deadlines_prints_envelope_json(tmp_path, capsys, monkeypatch):
    def fake_deadlines(storage, user_id="default", days=14, max_age_minutes=60, **kw):
        assert days == 7 and max_age_minutes == 60
        return {"data": [{"name": "Quiz"}], "fetched_at": "t", "age_minutes": 0, "from_cache": False}

    monkeypatch.setattr(tools, "get_deadlines", fake_deadlines)
    rc = cli.main(["--data-dir", str(tmp_path), "deadlines", "--days", "7"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["data"][0]["name"] == "Quiz"


def test_cli_maps_auth_error_to_exit_3(tmp_path, capsys, monkeypatch):
    from hub_lib.errors import AuthError

    def boom(storage, user_id="default", max_age_minutes=60, **kw):
        raise AuthError("learn", "expired")

    monkeypatch.setattr(tools, "get_announcements", boom)
    rc = cli.main(["--data-dir", str(tmp_path), "announcements"])
    assert rc == 3
    assert "expired" in capsys.readouterr().err


def test_cli_refresh_passes_scope(tmp_path, capsys, monkeypatch):
    def fake_refresh(storage, user_id="default", scope="all"):
        return {"refreshed": [scope], "errors": {}}

    monkeypatch.setattr(tools, "refresh_now", fake_refresh)
    rc = cli.main(["--data-dir", str(tmp_path), "refresh", "piazza"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["refreshed"] == ["piazza"]
