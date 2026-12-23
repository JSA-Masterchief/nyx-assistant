"""A minimal Ollama chat client with tool calling."""
from __future__ import annotations

import json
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
                   "options": {"temperature": self.c.temperature, "num_ctx": self.c.num_ctx, "num_predict": 400}}
        if tools:
            payload["tools"] = tools
        try:
            r = self.session.post(self.c.ollama_url + "/api/chat", json=payload, timeout=180,
                                  stream=on_text is not None)
        except requests.ConnectionError:
            raise LLMError("I can't reach Ollama. Is it running?")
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
