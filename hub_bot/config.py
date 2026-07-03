"""Bot configuration, stored next to the user's cookies — never in the repo."""
import json
import os

BOT_CONFIG_DEFAULTS = {
    "telegram_token": None,
    "anthropic_api_key": None,   # None -> SDK default resolution (env / ant profile)
    "model": "claude-haiku-4-5",  # owner's cost choice; set "claude-opus-4-8" for max quality
    "allowed_telegram_ids": [],
    "daily_message_quota": 200,
    "max_tool_rounds": 5,
    "history_max_messages": 12,
}


def load_bot_config(base_dir=None):
    base = (base_dir or os.environ.get("BRIGHTSPACE_HUB_DIR")
            or os.path.join(os.path.expanduser("~"), ".brightspace-student-hub"))
    path = os.path.join(base, "bot_config.json")
    if os.path.exists(path):
        with open(path) as f:
            return {**BOT_CONFIG_DEFAULTS, **json.load(f)}
    return dict(BOT_CONFIG_DEFAULTS)
