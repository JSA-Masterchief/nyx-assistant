import json

import pytest

import cortana.tools as _tools  # registers the tools
from cortana.registry import REGISTRY, Param, Registry, Tool, ToolError, tool
from cortana.safety import Risk


def test_catalog_is_small_and_valid():
    assert 12 <= len(REGISTRY) <= 20, "the model chooses better from a short menu"
    blob = json.dumps(REGISTRY.schemas())
    assert len(blob) < 7000, "every schema token is re-read on a cold start"
    for t in REGISTRY:
        fn = t.schema()["function"]
        assert fn["name"] == t.name and fn["description"]
        assert set(fn["parameters"]["required"]) <= set(fn["parameters"]["properties"])


def test_destructive_actions_need_confirmation():
    r = lambda tool_name, **a: REGISTRY.get(tool_name).effective_risk(a)    # noqa: E731
    assert r("close_app", name="chrome") == Risk.CONFIRM
    assert r("delete_file", path="x") == Risk.CONFIRM
    for action in ("shutdown", "restart", "sleep", "sign_out"):
        assert r("computer", action=action) == Risk.CONFIRM
    assert r("computer", action="lock") == Risk.ACTION
    assert r("memory", action="forget", text="x") == Risk.CONFIRM
    assert r("memory", action="recall", text="x") == Risk.SAFE
    assert r("files", action="open", path="C:/tmp/setup.exe") == Risk.CONFIRM
    assert r("files", action="open", path="C:/tmp/notes.txt") == Risk.ACTION
    assert r("files", action="read", path="C:/tmp/notes.txt") == Risk.SAFE


def test_outside_text_is_marked_untrusted():
    g = REGISTRY.get
    assert g("web_answer").is_untrusted({})
    assert g("files").is_untrusted({"action": "read"}) and not g("files").is_untrusted({"action": "list"})
    assert g("clipboard").is_untrusted({"action": "read"}) and not g("clipboard").is_untrusted({"action": "write"})


def test_validation_coerces_and_rejects():
    reg = Registry()
    tool("t", "test", params={"n": Param("integer", "n"), "mode": Param("string", "m", ["a", "b"])},
         required=["n"], registry=reg)(lambda n, mode="a": f"{n}{mode}")
    t = reg.get("t")
    assert t.validate({"n": "3", "junk": 1}) == {"n": 3}
    with pytest.raises(ToolError):
        t.validate({})
    with pytest.raises(ToolError):
        t.validate({"n": 1, "mode": "z"})
    with pytest.raises(ToolError):
        t.validate({"n": "three"})


def test_duplicate_names_rejected():
    reg = Registry()
    reg.add(Tool("x", "d", lambda: ""))
    with pytest.raises(ValueError):
        reg.add(Tool("x", "d", lambda: ""))
assert _tools.CTX is not None
