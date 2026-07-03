import json
from types import SimpleNamespace

from hub_bot.agent import HubAgent, build_system_prompt
from hub_lib.storage import FileStorage


def text_block(t):
    return SimpleNamespace(type="text", text=t)


def tool_block(name, args, id="tu_1"):
    return SimpleNamespace(type="tool_use", name=name, input=args, id=id)


class FakeClient:
    """Scripted messages.create responses."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.requests = []
        self.messages = self

    def create(self, **kwargs):
        # Snapshot messages: the agent mutates the same list after the call.
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        return self._responses.pop(0)


def make_agent(tmp_path, responses, **kw):
    storage = FileStorage(base_dir=str(tmp_path))
    return HubAgent(storage, client=FakeClient(responses), **kw)


def test_ask_plain_text_no_tools(tmp_path):
    resp = SimpleNamespace(stop_reason="end_turn", content=[text_block("hi there")])
    agent = make_agent(tmp_path, [resp])
    reply, history = agent.ask("hello")
    assert reply == "hi there"
    assert history[0]["role"] == "user" and history[-1]["role"] == "assistant"


def test_ask_runs_tool_loop_and_batches_results(tmp_path, monkeypatch):
    from hub_bot import agent as agent_mod

    executed = []

    def fake_execute(storage, name, args):
        executed.append((name, args))
        return json.dumps({"data": []})

    monkeypatch.setattr(agent_mod, "execute_tool", fake_execute)

    r1 = SimpleNamespace(stop_reason="tool_use", content=[
        text_block("checking..."),
        tool_block("get_deadlines", {"days": 7}, id="tu_a"),
        tool_block("get_piazza_unread", {}, id="tu_b"),
    ])
    r2 = SimpleNamespace(stop_reason="end_turn", content=[text_block("done")])
    agent = make_agent(tmp_path, [r1, r2])
    reply, _ = agent.ask("what's due and any piazza posts?")

    assert reply == "done"
    assert executed == [("get_deadlines", {"days": 7}), ("get_piazza_unread", {})]
    # Second request: assistant content appended verbatim + ONE user message with BOTH tool_results
    second = agent.client.requests[1]["messages"]
    assert second[-2]["role"] == "assistant" and second[-2]["content"] == r1.content
    results = second[-1]
    assert results["role"] == "user"
    assert [b["tool_use_id"] for b in results["content"]] == ["tu_a", "tu_b"]
    assert all(b["type"] == "tool_result" for b in results["content"])


def test_ask_caps_tool_rounds(tmp_path, monkeypatch):
    from hub_bot import agent as agent_mod

    monkeypatch.setattr(agent_mod, "execute_tool", lambda *a: "{}")
    looping = [SimpleNamespace(stop_reason="tool_use",
                               content=[tool_block("get_deadlines", {}, id=f"tu_{i}")])
               for i in range(10)]
    agent = make_agent(tmp_path, looping, max_tool_rounds=3)
    reply, _ = agent.ask("loop forever")
    assert len(agent.client.requests) == 3  # hard cap
    assert reply  # graceful fallback text, not an exception


def test_history_trimming_starts_on_user(tmp_path):
    resp = [SimpleNamespace(stop_reason="end_turn", content=[text_block(f"r{i}")]) for i in range(9)]
    agent = make_agent(tmp_path, resp, history_max_messages=4)
    history = None
    for i in range(9):
        _, history = agent.ask(f"q{i}", history=history)
    assert len(history) <= 4
    assert history[0]["role"] == "user"


def test_system_prompt_contains_date_and_tz(tmp_path):
    prompt = build_system_prompt({"timezone": "America/Toronto"})
    assert "America/Toronto" in prompt
    from datetime import datetime
    from zoneinfo import ZoneInfo
    assert datetime.now(ZoneInfo("America/Toronto")).strftime("%Y-%m-%d") in prompt
