import json

from hub_lib.storage import DEFAULT_CONFIG, FileStorage


def test_get_config_defaults_when_missing(tmp_path):
    s = FileStorage(base_dir=str(tmp_path))
    cfg = s.get_config()
    assert cfg["base_url"] == "https://learn.uwaterloo.ca"
    assert cfg == {**DEFAULT_CONFIG}


def test_get_config_merges_file_over_defaults(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"term_filter": "Spring 2026"}))
    s = FileStorage(base_dir=str(tmp_path))
    cfg = s.get_config()
    assert cfg["term_filter"] == "Spring 2026"
    assert cfg["base_url"] == DEFAULT_CONFIG["base_url"]  # default survives


def test_get_cookies_reads_service_file_or_none(tmp_path):
    cookies = [{"name": "d2lSessionVal", "value": "x", "domain": "learn.uwaterloo.ca"}]
    (tmp_path / "learn_cookies.json").write_text(json.dumps(cookies))
    s = FileStorage(base_dir=str(tmp_path))
    assert s.get_cookies("default", "learn") == cookies
    assert s.get_cookies("default", "piazza") is None


def test_cache_roundtrip_with_fetched_at(tmp_path):
    s = FileStorage(base_dir=str(tmp_path))
    assert s.get_cache("default", "deadlines_14") is None
    s.set_cache("default", "deadlines_14", [{"name": "Quiz 1"}])
    data, fetched_at = s.get_cache("default", "deadlines_14")
    assert data == [{"name": "Quiz 1"}]
    assert fetched_at.tzinfo is not None  # aware UTC timestamp
    assert (tmp_path / "cache_deadlines_14.json").exists()
