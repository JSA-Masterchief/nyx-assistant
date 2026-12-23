"""A minimal Ollama chat client with tool calling."""
from __future__ import annotations

import json
import os
import re
import uuid

import requests


class LLMError(Exception):
    pass


_TEXT_CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def extract_text_tool_calls(content: str) -> tuple[str, list[dict]]:
    """Small models sometimes print a tool call instead of making one.
    Recover <tool_call>{...}</tool_call> blocks from the text."""
    calls = []
    for m in _TEXT_CALL.finditer(content or ""):
        try:
            d = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(d, dict) and d.get("name"):
            calls.append({"function": {"name": d["name"], "arguments": d.get("arguments") or {}}})
    return _TEXT_CALL.sub("", content or "").strip(), calls


class Ollama:
    def __init__(self, config):
        self.c = config
        self.session = requests.Session()

    def chat(self, messages: list[dict], tools: list[dict] | None = None, on_text=None) -> dict:
        """One model turn. With on_text, the reply is streamed: on_text(delta)
        is called as words arrive, so speech can start before it's finished."""
        payload = {"model": self.c.model, "messages": messages, "stream": on_text is not None,
                   "keep_alive": "30m",
                   "options": {"temperature": self.c.temperature, "num_ctx": self.c.num_ctx, "num_predict": 160}}
        if tools:
            payload["tools"] = tools
        if self.c.model.startswith("qwen3:") and "2507" not in self.c.model and not os.environ.get("NYX_THINK"):
            payload["think"] = False                # hybrid Qwen3 models: answer directly, no long hidden reasoning
        try:
            r = self.session.post(self.c.ollama_url + "/api/chat", json=payload, timeout=180,
                                  stream=on_text is not None)
        except requests.ConnectionError:
            raise LLMError("I can't reach my thinking core, Chief. Is Ollama running?")
        except requests.Timeout:
            raise LLMError("The model took too long to answer.")
        if r.status_code == 404:
            raise LLMError(f"The model {self.c.model} isn't installed. Run: ollama pull {self.c.model}")
        if not r.ok:
            raise LLMError(f"Ollama error {r.status_code}: {r.text[:200]}")
        if on_text is None:
            data = r.json()
            msg = data.get("message") or {}
        else:
            content, calls, data = [], [], {}
            try:
                for line in r.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    m = data.get("message") or {}
                    if m.get("tool_calls"):
                        calls.extend(m["tool_calls"])
                    if m.get("content"):
                        content.append(m["content"])
                        on_text(m["content"])
                    if data.get("done"):
                        break
            except requests.RequestException:
                raise LLMError("The connection to the model dropped.")
            msg = {"role": "assistant", "content": "".join(content)}
            if calls:
                msg["tool_calls"] = calls
        if not msg.get("tool_calls"):
            text, calls = extract_text_tool_calls(msg.get("content", ""))
            if calls:
                msg = {**msg, "content": text, "tool_calls": calls}
        for tc in msg.get("tool_calls") or []:
            tc.setdefault("id", uuid.uuid4().hex[:8])
        msg["_stats"] = {k: data.get(k) for k in ("prompt_eval_count", "eval_count", "total_duration")}
        return msg

    def warm(self, messages: list[dict], tools: list[dict]) -> None:
        """Compute the fixed prompt prefix once at startup, so the first real
        question doesn't pay for it."""
        payload = {"model": self.c.model, "messages": messages + [{"role": "user", "content": "hi"}],
                   "stream": False, "keep_alive": "30m", "tools": tools,
                   "options": {"temperature": self.c.temperature, "num_ctx": self.c.num_ctx, "num_predict": 1}}
        try:
            self.session.post(self.c.ollama_url + "/api/chat", json=payload, timeout=300)
        except requests.RequestException:
            pass

    def health(self) -> tuple[bool, str]:
        try:
            tags = self.session.get(self.c.ollama_url + "/api/tags", timeout=4).json()
        except Exception:
            return False, f"Ollama isn't reachable at {self.c.ollama_url}"
        names = {m["name"] for m in tags.get("models", [])}
        if self.c.model not in names and self.c.model + ":latest" not in names:
            return False, f"model {self.c.model} not found; run: ollama pull {self.c.model}"
        return True, "ok"


# ------------------------------------------------------------ cloud models (optional)
# Same interface as Ollama: chat() returns {"role", "content", "tool_calls": [{"id", "function": {"name",
# "arguments": dict}}]}. Her history stays in one format; each client translates at the edge.

def _args(fn: dict) -> dict:
    a = fn.get("arguments") or {}
    if isinstance(a, str):
        try:
            a = json.loads(a)
        except json.JSONDecodeError:
            a = {}
    return a if isinstance(a, dict) else {}


def _with_ids(messages: list[dict]) -> list[dict]:
    """Make sure every tool result names the call it answers (cloud APIs insist)."""
    out, pending = [], []
    for m in messages:
        m = {k: v for k, v in m.items() if not k.startswith("_")}
        if m.get("role") == "assistant" and m.get("tool_calls"):
            calls = []
            for tc in m["tool_calls"]:
                tc = {**tc, "id": tc.get("id") or uuid.uuid4().hex[:8]}
                calls.append(tc)
            m["tool_calls"], pending = calls, [tc["id"] for tc in calls]
        elif m.get("role") == "tool":
            m["tool_call_id"] = m.get("tool_call_id") or (pending.pop(0) if pending else "")
            if not m["tool_call_id"]:
                continue                        # an orphaned result can't be sent; drop it
            if m["tool_call_id"] in pending:
                pending.remove(m["tool_call_id"])
        out.append(m)
    return out


def _cloud_error(r, provider: str) -> LLMError:
    if r.status_code in (401, 403):
        return LLMError(f"My {provider} key was rejected, Chief. Check NYX_API_KEY.")
    if r.status_code == 429:
        return LLMError(f"{provider} says we're sending too much. Give it a minute.")
    if r.status_code == 404:
        return LLMError(f"{provider} doesn't know the model I asked for. Check NYX_MODEL.")
    return LLMError(f"{provider} error {r.status_code}: {r.text[:200]}")


class OpenAICompatible:
    """OpenAI, or anything that speaks its API: Groq, OpenRouter, Together, Gemini's
    OpenAI endpoint, LM Studio, vLLM... Set NYX_BASE_URL for the others."""
    name = "OpenAI-compatible API"

    def __init__(self, config):
        self.c = config
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {config.api_key}"
        self._new_params = False                # newer OpenAI models want max_completion_tokens

    def _messages(self, messages):
        out = []
        for m in _with_ids(messages):
            if m["role"] == "assistant" and m.get("tool_calls"):
                out.append({"role": "assistant", "content": m.get("content") or None, "tool_calls": [
                    {"id": tc["id"], "type": "function",
                     "function": {"name": tc["function"]["name"], "arguments": json.dumps(_args(tc["function"]))}}
                    for tc in m["tool_calls"]]})
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m.get("content") or ""})
            else:
                out.append({"role": m["role"], "content": m.get("content") or ""})
        return out

    def chat(self, messages, tools=None, on_text=None) -> dict:
        payload = {"model": self.c.model, "messages": self._messages(messages)}
        if self._new_params:
            payload["max_completion_tokens"] = 1024
        else:
            payload.update(max_tokens=400, temperature=self.c.temperature)
        if tools:
            payload["tools"] = tools
        try:
            r = self.session.post(self.c.base_url + "/chat/completions", json=payload, timeout=60)
            if r.status_code == 400 and not self._new_params and "max_tokens" in r.text:
                self._new_params = True
                return self.chat(messages, tools, on_text)
        except requests.ConnectionError:
            raise LLMError(f"I can't reach {self.c.base_url}, Chief. Are we online?")
        except requests.Timeout:
            raise LLMError("The model took too long to answer.")
        if not r.ok:
            raise _cloud_error(r, "The API")
        m = (r.json().get("choices") or [{}])[0].get("message") or {}
        msg = {"role": "assistant", "content": m.get("content") or ""}
        calls = [{"id": tc.get("id") or uuid.uuid4().hex[:8],
                  "function": {"name": tc["function"]["name"], "arguments": _args(tc["function"])}}
                 for tc in m.get("tool_calls") or [] if tc.get("function")]
        if calls:
            msg["tool_calls"] = calls
        if on_text and msg["content"]:
            on_text(msg["content"])
        return msg

    def warm(self, messages, tools) -> None:
        pass                                    # nothing to load: the model is already running somewhere

    def health(self) -> tuple[bool, str]:
        if not self.c.api_key and "localhost" not in self.c.base_url and "127.0.0.1" not in self.c.base_url:
            return False, "no API key: set NYX_API_KEY"
        if not self.c.model:
            return False, "no model chosen: set NYX_MODEL"
        try:
            r = self.session.get(self.c.base_url + "/models", timeout=8)
        except requests.RequestException:
            return False, f"can't reach {self.c.base_url}"
        if r.status_code in (401, 403):
            return False, "the API key was rejected"
        return True, "ok"


class Anthropic:
    """Claude, through Anthropic's Messages API."""
    name = "Anthropic"
    VERSION = "2023-06-01"

    def __init__(self, config):
        self.c = config
        self.session = requests.Session()
        self.session.headers.update({"x-api-key": config.api_key, "anthropic-version": self.VERSION})

    @staticmethod
    def convert(messages: list[dict]) -> tuple[list[dict], list[dict]]:
        """Her history -> (system blocks, messages) in Anthropic's shape."""
        system, out = [], []

        def push(role, blocks):
            if out and out[-1]["role"] == role:
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role": role, "content": list(blocks)})
        for m in _with_ids(messages):
            role, text = m["role"], m.get("content") or ""
            if role == "system":
                if not out:
                    system.append({"type": "text", "text": text})
                else:                               # a mid-conversation correction
                    push("user", [{"type": "text", "text": f"(Note: {text})"}])
            elif role == "user":
                push("user", [{"type": "text", "text": text or "..."}])
            elif role == "assistant":
                blocks = [{"type": "text", "text": text}] if text.strip() else []
                blocks += [{"type": "tool_use", "id": tc["id"], "name": tc["function"]["name"],
                            "input": _args(tc["function"])} for tc in m.get("tool_calls") or []]
                push("assistant", blocks or [{"type": "text", "text": "..."}])
            elif role == "tool":
                push("user", [{"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": text or "(empty)"}])
        if system:                                  # the persona never changes: cache it with the tools
            system[0]["cache_control"] = {"type": "ephemeral"}
        if out and out[0]["role"] != "user":
            out.insert(0, {"role": "user", "content": [{"type": "text", "text": "(continuing)"}]})
        return system, out

    def chat(self, messages, tools=None, on_text=None) -> dict:
        system, msgs = self.convert(messages)
        payload = {"model": self.c.model, "max_tokens": 1024, "temperature": self.c.temperature,
                   "system": system, "messages": msgs}
        if tools:
            payload["tools"] = [{"name": t["function"]["name"], "description": t["function"]["description"],
                                 "input_schema": t["function"]["parameters"]} for t in tools]
        try:
            r = self.session.post(self.c.base_url + "/v1/messages", json=payload, timeout=60)
        except requests.ConnectionError:
            raise LLMError("I can't reach Anthropic, Chief. Are we online?")
        except requests.Timeout:
            raise LLMError("The model took too long to answer.")
        if not r.ok:
            raise _cloud_error(r, "Anthropic")
        data = r.json()
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        calls = [{"id": b["id"], "function": {"name": b["name"], "arguments": b.get("input") or {}}}
                 for b in data.get("content", []) if b.get("type") == "tool_use"]
        msg = {"role": "assistant", "content": text.strip()}
        if calls:
            msg["tool_calls"] = calls
        if on_text and msg["content"]:
            on_text(msg["content"])
        msg["_stats"] = data.get("usage")
        return msg

    def warm(self, messages, tools) -> None:
        pass

    def health(self) -> tuple[bool, str]:
        if not self.c.api_key:
            return False, "no Anthropic API key: set NYX_API_KEY (or ANTHROPIC_API_KEY)"
        try:
            r = self.session.get(self.c.base_url + "/v1/models", timeout=8)
        except requests.RequestException:
            return False, "can't reach Anthropic"
        if r.status_code in (401, 403):
            return False, "the Anthropic API key was rejected"
        return True, "ok"


def make_llm(config):
    """The model client for the configured provider (local Ollama unless told otherwise)."""
    provider = (config.provider or "ollama").lower()
    if provider in ("anthropic", "claude"):
        return Anthropic(config)
    if provider in ("openai", "openai-compatible", "compatible", "groq", "openrouter", "together", "gemini", "lmstudio"):
        return OpenAICompatible(config)
    return Ollama(config)
