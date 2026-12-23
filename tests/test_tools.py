import datetime as dt
from pathlib import Path

import pytest

from nyx import intents
from nyx.registry import REGISTRY, ToolError
from nyx.tools import apps, files
from nyx.tools.productivity import parse_at, safe_eval

INDEX = {"spotify": "shell:AppsFolder\\Spotify!App", "google chrome": "C:/x/Google Chrome.lnk",
         "visual studio code": "C:/x/Code.lnk", "visual studio 2022": "C:/x/VS.lnk", "whatsapp": "shell:WA"}


@pytest.mark.parametrize("said,expected", [
    ("Spotify", "spotify"), ("chrome", "google chrome"), ("vs code", "visual studio code"),
    ("spotfy", "spotify"), ("whats app", "whatsapp"), ("pod bay doors", None), ("word", None),
])
def test_resolve_app(said, expected):
    hit = apps.resolve_app(said, INDEX)
    assert (hit[0] if hit else None) == expected


def test_builtin_aliases_need_no_index():
    assert apps.resolve_app("calculator", {}) == ("calculator", "calc.exe")
    assert apps.resolve_app("settings", {})[1] == "ms-settings:"


def test_protected_processes_are_never_closed():
    for name in ("explorer", "svchost", "python", "ollama", "file explorer"):
        assert apps.matching_processes(name) == []
    with pytest.raises(ToolError):
        apps.close_app("explorer")


@pytest.mark.parametrize("expr,value", [
    ("2+2", 4), ("15% of 2400", 360), ("(3+4)*12", 84), ("sqrt(81)", 9), ("2^10", 1024),
    ("12 x 7", 84), ("10 divided by 4", 2.5), ("3 times 5", 15), ("1,000 + 1", 1001), ("-5 + pi", -5 + 3.141592653589793),
])
def test_calculator(expr, value):
    assert safe_eval(expr) == pytest.approx(value)


@pytest.mark.parametrize("expr", [
    "__import__('os').system('calc')", "open('x')", "(1).__class__", "9**9**9", "factorial(10000)",
    "lambda: 1", "[1]*10", "x + 1", "1/0", "a" * 300,
])
def test_calculator_refuses_anything_but_arithmetic(expr):
    with pytest.raises(ToolError):
        safe_eval(expr)


NOW = dt.datetime(2026, 12, 23, 14, 0)


@pytest.mark.parametrize("text,expected", [
    ("17:30", (23, 17, 30)), ("5pm", (23, 17, 0)), ("5:45 p.m.", (23, 17, 45)), ("9am", (24, 9, 0)),
    ("at 5", (23, 17, 0)), ("tomorrow 9am", (24, 9, 0)), ("noon", (24, 12, 0)), ("midnight", (24, 0, 0)),
    ("12am", (24, 0, 0)), ("15:05", (23, 15, 5)),
])
def test_parse_at(text, expected):
    t = parse_at(text, NOW)
    assert (t.day, t.hour, t.minute) == expected


@pytest.mark.parametrize("bad", ["25:00", "13pm", "half past", ""])
def test_parse_at_rejects(bad):
    with pytest.raises(ToolError):
        parse_at(bad, NOW)


def test_delete_guard(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Desktop").mkdir(parents=True)
    (home / "AppData" / "Local").mkdir(parents=True)
    victim = home / "Desktop" / "old.txt"
    victim.write_text("x")
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(files, "known_folder", lambda n: home / n.capitalize() if n == "desktop" else None)
    assert files.deletable(victim) is None
    assert "main folders" in files.deletable(home / "Desktop")
    assert "user folder" in files.deletable(tmp_path)
    assert "app or system" in files.deletable(home / "AppData" / "Local")
    assert "doesn't exist" in files.deletable(home / "nope.txt")


def test_reminder_and_notes_tools(memory):
    t = REGISTRY.get("reminders")
    assert "Timer" in t.func(action="timer", minutes=5, text="tea")
    assert "Reminder" in t.func(action="remind", text="call mum", at_time="tomorrow 9am")
    listed = t.func(action="list")
    assert "tea" in listed and "call mum" in listed
    with pytest.raises(ToolError):
        t.func(action="remind", text="x")
    n = REGISTRY.get("notes")
    n.func(action="add", text="buy tabla strings")
    assert "tabla strings" in n.func(action="list")


def test_memory_tool(memory):
    m = REGISTRY.get("memory")
    m.func(action="remember", text="The user's favourite colour is teal")
    assert "teal" in m.func(action="recall", text="favourite colour")
    assert "teal" in REGISTRY.get("memory").summary({"action": "forget", "text": "colour"})
    m.func(action="forget", text="colour")
    assert memory.facts() == []


@pytest.mark.parametrize("said,expected", [
    ("what time is it?", ("get_datetime", {})),
    ("Volume up please", ("media", {"action": "volume_up"})),
    ("set volume to 30%", ("media", {"action": "set_volume", "level": 30})),
    ("next song", ("media", {"action": "next"})),
    ("set a timer for 90 seconds", ("reminders", {"action": "timer", "minutes": 1.5})),
    ("10 minute timer", ("reminders", {"action": "timer", "minutes": 10.0})),
    ("lock the computer", ("computer", {"action": "lock"})),
    ("what's 15% of 80", ("calculate", {"expression": "15% of 80"})),
    ("open youtube.com", ("browse", {"target": "youtube.com"})),
    ("how many tabs do I have open on my browser?", ("system_status", {"what": "tabs"})),
    ("how many tabs are open", ("system_status", {"what": "tabs"})),
    ("what apps are open", ("system_status", {"what": "windows"})),
    ("how's my battery", ("system_status", {"what": "battery"})),
    ("switch to whatsapp", ("window", {"action": "focus", "name": "whatsapp"})),
    ("switch to my youtube tab", ("browser_tab", {"action": "switch", "title": "youtube"})),
    ("take me back to my chrome window", ("window", {"action": "focus", "name": "chrome"})),
    ("minimize spotify", ("window", {"action": "minimize", "name": "spotify"})),
    ("play lofi beats on youtube", ("play", {"query": "lofi beats", "where": "youtube"})),
    ("play saadgi by nfak", ("play", {"query": "saadgi by nfak", "where": "youtube"})),
    ("can you play saadgi by nfak from youtube", ("play", {"query": "saadgi by nfak", "where": "youtube"})),
    ("i want to listen to blinding lights", ("play", {"query": "blinding lights", "where": "youtube"})),
    ("play the song tum hi ho", ("play", {"query": "tum hi ho", "where": "youtube"})),
    ("play", ("media", {"action": "play_pause"})),
    ("put some music on", ("play", {"query": "chill lofi music mix", "where": "youtube"})),
    ("remind me to drink water in 20 minutes", ("reminders", {"action": "remind", "text": "drink water", "minutes": 20.0})),
    ("remind me to call mum at 6pm", ("reminders", {"action": "remind", "text": "call mum", "at_time": "6pm"})),
    ("remind me in 1 hour to stretch", ("reminders", {"action": "remind", "text": "stretch", "minutes": 60.0})),
    ("play something chill", ("play", {"query": "chill lofi music mix", "where": "youtube"})),
    ("what's happening in tech", ("news", {"topic": "tech"})),
    ("cricket news", ("news", {"topic": "cricket"})),
    ("type hello world in notepad", ("keyboard", {"action": "type", "text": "hello world", "app": "notepad"})),
    ("dark mode on", ("settings", {"what": "dark_mode"})),
    ("open my latest download", ("files", {"action": "latest_download"})),
    ("what's the news", ("news", {})),
])
def test_fast_paths(said, expected):
    assert intents.match(said) == expected


@pytest.mark.parametrize("said", [
    "tell me a joke", "shut down the computer", "close chrome", "delete my notes",
    "open my downloads folder", "what's the weather", "open the pod bay doors",
])
def test_everything_else_goes_to_the_model(said, monkeypatch):
    monkeypatch.setattr(apps, "app_index", lambda refresh=False: INDEX)
    assert intents.match(said) is None


def test_fast_path_opens_known_apps(monkeypatch):
    monkeypatch.setattr(apps, "app_index", lambda refresh=False: INDEX)
    assert intents.match("open spotify") == ("open_app", {"name": "spotify"})
    assert intents.match("could you launch vs code") == ("open_app", {"name": "vs code"})
    assert intents.match("can u open whatsapp?") == ("open_app", {"name": "whatsapp"})
    assert intents.match("pls open spotify") == ("open_app", {"name": "spotify"})


def test_best_tab_matches_by_words_and_playing():
    from nyx.tools.desktop import best_tab
    tabs = [{"hwnd": 1, "index": 0, "title": "ACT and Mimic Deep Dive - Claude"},
            {"hwnd": 1, "index": 1, "title": "(7) SAADGI - Nusrat Fateh Ali Khan - Jxona #remix - YouTube - Audio playing"},
            {"hwnd": 1, "index": 2, "title": "How to Build RAG From Scratch - YouTube"}]
    assert best_tab("saadgi by nfak", tabs)["index"] == 1
    assert best_tab("SAADGI - Nusrat Fateh Ali Khan - Jxona remix nusratfat", tabs)["index"] == 1
    assert best_tab("the tab playing music", tabs)["index"] == 1
    assert best_tab("rag tutorial", tabs)["index"] == 2
    assert best_tab("zebra", tabs) is None
