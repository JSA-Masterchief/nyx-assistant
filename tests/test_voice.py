import numpy as np
import pytest

from nyx.voice.tts import chime, speakable
from nyx.voice.vad import FRAME, RATE, Segmenter
from nyx.voice.wake import find_wake


@pytest.mark.parametrize("heard,woke,command", [
    ("Nyx, what time is it?", True, "what time is it"),
    ("Hey Nix open Spotify.", True, "open Spotify"),
    ("Knicks. Set a timer for five minutes.", True, "Set a timer for five minutes"),
    ("okay so Nicks lock the screen", True, "lock the screen"),
    ("Nyx.", True, ""),
    ("I was reading about Nyx", False, ""),
    ("Nick, open my notes", False, ""),
    ("Next song please", False, ""),
    ("", False, ""),
])
def test_wake_word(heard, woke, command):
    assert find_wake(heard) == (woke, command)


@pytest.mark.parametrize("heard,woke,command", [
    ("Cortana, what time is it?", True, "what time is it"),
    ("Hey Cortana open Spotify.", True, "open Spotify"),
    ("Kortana. Set a timer for five minutes.", True, "Set a timer for five minutes"),
    ("Cortina, play music", True, "play music"),
    ("Cor tana what's up", True, "what's up"),
    ("Cortana.", True, ""),
    ("okay so Cortana lock the screen", True, "lock the screen"),
    ("I was reading about Cortana from Halo", False, ""),
    ("Let's get some pizza tonight", False, ""),
    ("Carton of milk please", False, ""),
    ("", False, ""),
])
def test_a_longer_name_as_wake_word(heard, woke, command):
    assert find_wake(heard, "cortana") == (woke, command)


def tone(seconds, amp=0.2, f=220):
    t = np.arange(int(RATE * seconds)) / RATE
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)


def run(signal):
    seg, out = Segmenter(), []
    for i in range(0, len(signal) - FRAME + 1, FRAME):
        u = seg.push(signal[i:i + FRAME])
        if u is not None:
            out.append(u)
    return out


def quiet(seconds):
    return np.random.default_rng(1).normal(0, 0.002, int(RATE * seconds)).astype(np.float32)


def test_vad_finds_one_utterance_and_ends_on_silence():
    out = run(np.concatenate([quiet(1), tone(1.2), quiet(1.5)]))
    assert len(out) == 1
    assert 1.2 <= len(out[0]) / RATE <= 2.4            # speech + pre-roll + the silence that ended it


def test_vad_separates_two_utterances():
    assert len(run(np.concatenate([quiet(1), tone(0.8), quiet(1.2), tone(0.8), quiet(1.2)]))) == 2


def test_vad_ignores_clicks_and_steady_noise():
    click = np.zeros(int(RATE * 0.03), np.float32) + 0.3
    assert run(np.concatenate([quiet(1), click, quiet(1), quiet(2) * 3])) == []


def test_vad_caps_long_speech():
    out = run(np.concatenate([quiet(0.5), tone(20), quiet(1)]))
    assert out and len(out[0]) / RATE <= 15.5


def test_speakable_and_chime():
    assert speakable("It's **31°C**, 40% humidity: https://x.y/z") == "It's 31 degrees, 40 percent humidity: a link"
    c = chime("wake")
    assert c.dtype == np.float32 and 0 < np.abs(c).max() < 1


def test_her_pitch_never_leaves_the_natural_band():
    """Resampled too far she sounds thick or squeaky; every mood's melody,
    with its base pitch and the jitter, stays well inside the band."""
    from nyx.voice.tts import _STYLE, _contour, PITCH_MIN, PITCH_MAX
    u = np.linspace(0, 1, 200)
    for mood, st in _STYLE.items():
        curve = _contour(mood, u) * st["pitch"]
        assert PITCH_MIN - 0.001 <= curve.min() and curve.max() <= PITCH_MAX + 0.001, mood   # render clamps too
    assert 0.96 <= PITCH_MIN and PITCH_MAX <= 1.05
