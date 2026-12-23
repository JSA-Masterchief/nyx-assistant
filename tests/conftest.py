import pytest

import cortana.tools as tools
from cortana.config import Config
from cortana.memory import Memory


class FakeLLM:
    """Plays back scripted model turns and records what it was sent."""

    def __init__(self, *turns):
        self.turns = list(turns)
        self.calls = []

    def chat(self, messages, tools=None, on_text=None):
        self.calls.append([dict(m) for m in messages])
        turn = self.turns.pop(0) if self.turns else {"content": "Done."}
        if isinstance(turn, str):
            turn = {"content": turn}
        if on_text and turn.get("content"):
            for word in turn["content"].split(" "):
                on_text(word + " ")
        return {"role": "assistant", **turn}


def call(name, **args):
    return {"tool_calls": [{"function": {"name": name, "arguments": args}}], "content": ""}


@pytest.fixture
def memory(tmp_path):
    m = Memory(tmp_path / "test.db")
    m.start_session()
    tools.CTX.memory, tools.CTX.config = m, Config(data_dir=tmp_path)
    yield m
    m.close()
    tools.CTX.memory = None
