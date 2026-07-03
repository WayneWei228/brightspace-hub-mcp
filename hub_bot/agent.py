"""Manual Anthropic tool-use loop over the hub_lib tools (single user).

Supports two providers with the same messages.create surface:
- "anthropic": first-party API (key from bot_config or SDK env resolution)
- "bedrock":   AWS Bedrock via AnthropicBedrock; auth via the
  AWS_BEARER_TOKEN_BEDROCK env var (read natively by the SDK) or the
  standard AWS credential chain. Bedrock model IDs carry the anthropic.
  prefix (e.g. the global inference profile global.anthropic.claude-sonnet-4-6).
"""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import BOT_CONFIG_DEFAULTS
from .tools_bridge import TOOL_DEFS, execute_tool

DEFAULT_MODELS = {
    "anthropic": "claude-haiku-4-5",
    "bedrock": "global.anthropic.claude-sonnet-4-6",
}


def resolve_provider(config):
    provider = (config or {}).get("provider") or "auto"
    if provider == "auto":
        has_bedrock = (config or {}).get("aws_bearer_token") or os.environ.get("AWS_BEARER_TOKEN_BEDROCK")
        return "bedrock" if has_bedrock else "anthropic"
    return provider


def make_client(config):
    """Build the right SDK client for the resolved provider."""
    import anthropic

    if resolve_provider(config) == "bedrock":
        # api_key=None -> the SDK falls back to AWS_BEARER_TOKEN_BEDROCK env.
        return anthropic.AnthropicBedrock(
            aws_region=config.get("aws_region") or "us-east-1",
            api_key=config.get("aws_bearer_token"),
        )
    api_key = config.get("anthropic_api_key")
    return anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

_SYSTEM_TEMPLATE = """You are a UWaterloo student's personal academic assistant with live access \
to their Learn (Brightspace), Crowdmark, and Piazza data through tools.

Today is {today} ({tz}).

Rules:
- Answer in the same language the user writes in (English or Chinese).
- Use the tools for any question about deadlines, announcements, grades, or Piazza; \
never invent course data. Data is cached ~60 minutes — only mention freshness if it is stale or the user asks.
- If a tool returns {{"error": "auth", ...}}, tell the user which service needs a re-login \
via the brightspace-student-hub login flow, and answer what you can from other tools.
- Keep replies short and chat-friendly (this is a messaging app): lead with the answer, \
use compact lists, no headers, under 3500 characters."""


def build_system_prompt(config):
    tz_name = (config or {}).get("timezone") or "America/Toronto"
    today = datetime.now(ZoneInfo(tz_name)).strftime("%Y-%m-%d (%A)")
    return _SYSTEM_TEMPLATE.format(today=today, tz=tz_name)


class HubAgent:
    def __init__(self, storage, user_id="default", client=None, bot_config=None, model=None,
                 max_tool_rounds=None, max_tokens=2048, history_max_messages=None):
        cfg = {**BOT_CONFIG_DEFAULTS, **(bot_config or {})}
        self.storage = storage
        self.user_id = user_id
        self.model = model or cfg.get("model") or DEFAULT_MODELS[resolve_provider(cfg)]
        self.max_tool_rounds = max_tool_rounds if max_tool_rounds is not None else cfg["max_tool_rounds"]
        self.max_tokens = max_tokens
        self.history_max_messages = (history_max_messages if history_max_messages is not None
                                     else cfg["history_max_messages"])
        self.client = client if client is not None else make_client(cfg)

    def _trim(self, messages):
        trimmed = messages[-self.history_max_messages:]
        # History must start on a user message (API requires user first).
        while trimmed and trimmed[0]["role"] != "user":
            trimmed = trimmed[1:]
        return trimmed

    def ask(self, text, history=None):
        """One user turn. Returns (reply_text, new_history)."""
        messages = list(history or []) + [{"role": "user", "content": text}]
        system = build_system_prompt(self.storage.get_config(self.user_id))

        response = None
        for _ in range(self.max_tool_rounds):
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                tools=TOOL_DEFS,
                messages=messages,
            )
            if response.stop_reason != "tool_use":
                break
            tool_blocks = [b for b in response.content if b.type == "tool_use"]
            messages.append({"role": "assistant", "content": response.content})
            # ALL tool results go back in ONE user message.
            messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": b.id,
                 "content": execute_tool(self.storage, b.name, dict(b.input))}
                for b in tool_blocks
            ]})

        reply = "".join(b.text for b in (response.content if response else []) if b.type == "text").strip()
        if not reply:
            reply = "抱歉，这个问题我查了太多轮还没查完，请换个更具体的问法。"
        messages.append({"role": "assistant", "content": reply})
        return reply, self._trim(messages)
