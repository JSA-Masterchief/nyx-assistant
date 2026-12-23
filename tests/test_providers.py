"""Cloud model clients: her history translates correctly, and replies come back in one shape."""
from __future__ import annotations

from types import SimpleNamespace

from nyx.config import Config
from nyx.llm import Anthropic, Ollama, OpenAICompatible, make_llm

HISTORY = [
    {"role": "system", "content": "You are Nyx."},
    {"role": "system", "content": "Memory: he plays tabla."},
    {"role": "user", "content": "open brave incognito"},
    {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "function": {"name": "open_app",
                                                         "arguments": {"name": "brave", "args": "--incognito"}}}]},
    {"role": "tool", "content": "Opened Brave with --incognito.", "tool_name": "open_app", "tool_call_id": "c1"},
    {"role": "system", "content": "Answer briefly."},
    {"role": "user", "content": "thanks"},
]
TOOLS = [{"type": "function", "function": {"name": "open_app", "description": "Open an app.",
                                           "parameters": {"type": "object", "properties": {}, "required": []}}}]


class FakeResponse:
    def __init__(self, data, status=200):
        self.status_code, self._data, self.text = status, data, str(data)
        self.ok = status < 400

    def json(self):
        return self._data


def cfg(**kw):
    c = Config()
    c.provider, c.api_key, c.base_url = kw.get("provider", "ollama"), "k", kw.get("base_url", "https://x")
    c.model = kw.get("model", "m")
    return c


def test_anthropic_history_translation():
    system, msgs = Anthropic.convert(HISTORY)
    assert [b["text"] for b in system] == ["You are Nyx.", "Memory: he plays tabla."]
    assert system[0]["cache_control"] == {"type": "ephemeral"}          # persona + tools are cached
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]   # roles alternate
    use = msgs[1]["content"][0]
    assert use == {"type": "tool_use", "id": "c1", "name": "open_app", "input": {"name": "brave", "args": "--incognito"}}
    result, note, thanks = msgs[2]["content"]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "c1"
    assert note["text"] == "(Note: Answer briefly.)" and thanks["text"] == "thanks"


def test_anthropic_reply_parsing():
    a = Anthropic(cfg(provider="anthropic"))
    sent = {}

    def post(url, json, timeout):
        sent.update(url=url, payload=json)
        return FakeResponse({"content": [{"type": "text", "text": "On it."},
                                         {"type": "tool_use", "id": "t9", "name": "open_app", "input": {"name": "x"}}]})
    a.session = SimpleNamespace(post=post)
    msg = a.chat(HISTORY, TOOLS)
    assert sent["url"].endswith("/v1/messages")
    assert sent["payload"]["tools"][0]["input_schema"]["type"] == "object"
    assert msg["content"] == "On it."
    assert msg["tool_calls"] == [{"id": "t9", "function": {"name": "open_app", "arguments": {"name": "x"}}}]


def test_openai_history_translation_and_parsing():
    o = OpenAICompatible(cfg(provider="openai"))
    out = o._messages(HISTORY)
    call = out[3]["tool_calls"][0]
    assert call["type"] == "function" and call["function"]["arguments"] == '{"name": "brave", "args": "--incognito"}'
    assert out[4] == {"role": "tool", "tool_call_id": "c1", "content": "Opened Brave with --incognito."}

    def post(url, json, timeout):
        return FakeResponse({"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "z", "type": "function", "function": {"name": "open_app", "arguments": '{"name": "brave"}'}}]}}]})
    o.session = SimpleNamespace(post=post)
    msg = o.chat(HISTORY, TOOLS)
    assert msg["content"] == "" and msg["tool_calls"][0]["function"]["arguments"] == {"name": "brave"}


def test_tool_results_without_ids_are_matched_to_their_call():
    o = OpenAICompatible(cfg(provider="openai"))
    hist = [{"role": "user", "content": "hi"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "a", "arguments": {}}}]},
            {"role": "tool", "content": "done", "tool_name": "a"}]
    out = o._messages(hist)
    assert out[2]["tool_call_id"] == out[1]["tool_calls"][0]["id"] != ""


def test_provider_is_chosen_from_settings(monkeypatch):
    for k in ("NYX_PROVIDER", "NYX_MODEL", "NYX_API_KEY", "NYX_BASE_URL", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert isinstance(make_llm(Config.from_env()), Ollama)                      # local by default
    monkeypatch.setenv("NYX_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    c = Config.from_env()
    assert isinstance(make_llm(c), Anthropic) and c.api_key == "sk-test" and c.model.startswith("claude-")
    monkeypatch.setenv("NYX_PROVIDER", "openai")
    monkeypatch.setenv("NYX_BASE_URL", "https://api.groq.com/openai/v1/")
    monkeypatch.setenv("NYX_MODEL", "some-model")
    c = Config.from_env()
    assert isinstance(make_llm(c), OpenAICompatible)
    assert c.base_url == "https://api.groq.com/openai/v1" and c.model == "some-model"
