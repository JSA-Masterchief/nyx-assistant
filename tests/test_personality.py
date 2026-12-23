from nyx import personality as P
from nyx.agent import quick_reply


def test_never_the_same_line_twice_in_a_row():
    lines = [P.pick("t", ["a", "b", "c"]) for _ in range(200)]
    assert all(x != y for x, y in zip(lines, lines[1:]))
    assert set(lines) == {"a", "b", "c"}            # and it does vary


def test_lines_are_filled_in():
    for _ in range(30):
        line = P.action_line("open_app", {"name": "whatsapp"}, "Opened Whatsapp.")
        assert "Whatsapp" in line and "{" not in line
        line = P.action_line("calculate", {"expression": "15% of 80"}, "15% of 80 = 12")
        assert "12" in line and "{" not in line
        line = P.action_line("get_datetime", {}, "It's Wednesday, 23 December 2026, 5:42 PM.")
        assert "5:42 PM" in line
        line = P.action_line("media", {"action": "set_volume", "level": 30}, "Volume set to 30%.")
        assert "30" in line
        line = P.action_line("reminders", {"action": "timer", "minutes": 5}, "Timer 3 set for 5 minutes.")
        assert "5 minutes" in line


def test_everything_greets_and_calls_him_chief():
    for part, lines in P.GREETING.items():
        for line in lines:
            assert "{" not in line.format(chief="Chief")
    assert any("Chief" in P.pick("w", P.WAKE) for _ in range(40))


def test_failures_and_refusals_stay_in_voice():
    out = P.failed("couldn't find an app called zork in the Start Menu")
    assert "Couldn't find an app called zork" in out
    assert quick_reply("The user said no, so this was not done.", "close_app", {}) in [
        x.format(chief=P.TITLE) for x in P.DECLINED]


def test_unknown_tools_fall_back_to_the_result():
    assert P.action_line("notes", {"action": "list"}, "You have no notes.") == "You have no notes."


def test_tabs_are_summarised_for_speaking():
    result = ("14 tabs open across 1 browser window.\nBrave window with 14 tabs: Training Round Explorer; "
              "CoHo RL: Every File in Order; Lofi beats - YouTube; and 2 more")
    out = P.action_line("system_status", {"what": "tabs"}, result)
    assert out.startswith("You've got 14 tabs open, including Training Round Explorer")
    assert "Lofi beats" in out and "YouTube" not in out and "Brave window" not in out
    assert any(q.format(chief=P.TITLE) in out for q in P._TAB_QUIPS)      # 10+ tabs earn a comment


def test_news_and_windows_are_summarised():
    news = "Top headlines:\n- A big thing happened - Reuters\n- Another - BBC\n- Third - AP\n- Fourth - X"
    assert P.action_line("news", {}, news).endswith("A big thing happened. Another. Third.")
    wins = "brave: a page\ncode: main.py\nWhatsApp: chat"
    assert P.summary("system_status", {"what": "windows"}, wins) == "You've got Brave, VS Code and WhatsApp open."
