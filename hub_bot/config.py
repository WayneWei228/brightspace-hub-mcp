"""Bot configuration, stored next to the user's cookies — never in the repo."""
import json
import os

BOT_CONFIG_DEFAULTS = {
    "telegram_token": None,
    # Provider: "anthropic" (first-party API), "bedrock" (AWS Bedrock), or
    # "auto" — bedrock when AWS_BEARER_TOKEN_BEDROCK is set, else anthropic.
    "provider": "auto",
    "anthropic_api_key": None,   # anthropic provider; None -> SDK env resolution
    "aws_region": "us-east-1",   # bedrock provider
    "aws_bearer_token": None,    # bedrock provider; None -> AWS_BEARER_TOKEN_BEDROCK env
    "model": None,               # None -> per-provider default (see agent.DEFAULT_MODELS)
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
