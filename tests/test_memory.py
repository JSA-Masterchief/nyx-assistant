import time

from cortana.memory import Memory


def test_facts_dedupe_recall_and_forget(memory):
    a = memory.remember("My sister is called Simran.")
    assert memory.remember("my sister is called simran") == a
    memory.remember("I play tabla on weekends")
    memory.remember("Favourite food is rajma chawal")
    assert memory.recall("what's my sister's name")[0][1].startswith("My sister")
    hits = memory.matching_facts("tabla")
    assert len(hits) == 1
    memory.forget([i for i, _ in hits])
    assert all("tabla" not in t for _, t in memory.facts())


def test_reminders_fire_once(memory):
    now = time.time()
    memory.add_reminder("stretch", now - 1)
    later = memory.add_reminder("call mum", now + 3600)
    assert [r.text for r in memory.due_reminders(now)] == ["stretch"]
    assert memory.due_reminders(now) == []
    assert memory.cancel_reminder(later) and memory.pending_reminders() == []


def test_survives_restart(tmp_path):
    m = Memory(tmp_path / "x.db")
    m.remember("Home city is Pune")
    m.add_note("buy strings")
    m.close()
    m = Memory(tmp_path / "x.db")
    assert m.facts()[0][1] == "Home city is Pune" and m.notes()[0][1] == "buy strings"
    m.close()
