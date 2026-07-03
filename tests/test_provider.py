from types import SimpleNamespace

import anthropic

from hub_bot.agent import DEFAULT_MODELS, HubAgent, make_client, resolve_provider
from hub_lib.storage import FileStorage


def test_resolve_provider_auto_follows_bedrock_env(monkeypatch):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    assert resolve_provider({"provider": "auto"}) == "anthropic"
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "tok")
    assert resolve_provider({"provider": "auto"}) == "bedrock"
    assert resolve_provider({}) == "bedrock"  # missing -> auto
    assert resolve_provider({"provider": "anthropic"}) == "anthropic"  # explicit wins


def test_make_client_bedrock(monkeypatch):
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "tok")
    client = make_client({"provider": "bedrock", "aws_region": "us-west-2"})
    assert isinstance(client, anthropic.AnthropicBedrock)
    assert client.aws_region == "us-west-2"


def test_make_client_anthropic_with_key(monkeypatch):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    client = make_client({"provider": "anthropic", "anthropic_api_key": "sk-test"})
    assert isinstance(client, anthropic.Anthropic)
    assert client.api_key == "sk-test"


def test_agent_model_defaults_per_provider(tmp_path, monkeypatch):
    fake = SimpleNamespace(messages=None)
    storage = FileStorage(base_dir=str(tmp_path))

    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "tok")
    agent = HubAgent(storage, client=fake)
    assert agent.model == DEFAULT_MODELS["bedrock"] == "global.anthropic.claude-sonnet-4-6"

    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK")
    agent = HubAgent(storage, client=fake)
    assert agent.model == DEFAULT_MODELS["anthropic"]

    # Explicit model in bot_config always wins.
    agent = HubAgent(storage, client=fake, bot_config={"model": "claude-opus-4-8"})
    assert agent.model == "claude-opus-4-8"
