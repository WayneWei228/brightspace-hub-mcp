import json

from hub_bot.config import BOT_CONFIG_DEFAULTS, load_bot_config


def test_defaults_when_missing(tmp_path):
    cfg = load_bot_config(base_dir=str(tmp_path))
    assert cfg == BOT_CONFIG_DEFAULTS
    assert cfg["model"] is None  # resolved per provider in agent.DEFAULT_MODELS
    assert cfg["provider"] == "auto"
    assert cfg["telegram_token"] is None


def test_file_merges_over_defaults(tmp_path):
    (tmp_path / "bot_config.json").write_text(json.dumps(
        {"telegram_token": "123:abc", "allowed_telegram_ids": [42]}))
    cfg = load_bot_config(base_dir=str(tmp_path))
    assert cfg["telegram_token"] == "123:abc"
    assert cfg["allowed_telegram_ids"] == [42]
    assert cfg["daily_message_quota"] == 200  # default survives
