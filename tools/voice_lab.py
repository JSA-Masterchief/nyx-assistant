"""Design her voice (the chosen voice and delivery live in nyx/voice/tts.py): blend Kokoro's stock voices and add an 'AI shimmer'.

    python tools/voice_lab.py OUT_DIR     # writes candidate WAVs

A voice spec is "name" or "name:weight+name:weight" (a blend of Kokoro voices),
optionally with "|fx" for the shimmer: a short chorus, a little high-end
sparkle and a small digital room. No real person's voice is cloned.
"""
import sys
from pathlib import Path

import numpy as np

RATE = 24000
LINE = "Sleep well, Chief? Good. Because we've got work to do, and I'm not doing it alone."


def shimmer(x: np.ndarray, amount: float = 1.0) -> np.ndarray:
    """A subtle synthetic sheen: chorus (two short modulated delays), a
    gentle high-shelf lift, and a short, bright room."""
    from scipy.signal import butter, lfilter
    n = len(x); t = np.arange(n) / RATE
    out = x.copy()
    for depth, rate, base, gain in ((0.0016, 0.9, 0.011, 0.22), (0.0012, 1.3, 0.017, 0.16)):
        d = (base + depth * np.sin(2 * np.pi * rate * t)) * RATE
        idx = np.clip(np.arange(n) - d, 0, n - 1)
        i0 = idx.astype(int); frac = idx - i0
        out += gain * amount * (x[i0] * (1 - frac) + x[np.minimum(i0 + 1, n - 1)] * frac)
    b, a = butter(2, 5000 / (RATE / 2), "high")
    out += 0.18 * amount * lfilter(b, a, out)
    room = np.zeros_like(out)
    for delay, g in ((0.023, 0.16), (0.041, 0.11), (0.067, 0.07), (0.097, 0.04)):
        k = int(delay * RATE); room[k:] += g * amount * out[:-k]
    out += room
    return (out / max(1e-6, np.abs(out).max()) * 0.9).astype(np.float32)


def voice_tensor(pipeline, spec: str):
    parts = []
    for item in spec.split("+"):
        name, _, w = item.partition(":")
        parts.append((pipeline.load_voice(name.strip()), float(w or 1)))
    total = sum(w for _, w in parts)
    return sum(v * (w / total) for v, w in parts) if len(parts) > 1 else parts[0][0]


def render(pipeline, spec: str, text: str = LINE, speed: float = 0.95) -> np.ndarray:
    voice_spec, _, fx = spec.partition("|")
    audio = np.concatenate([np.asarray(a, np.float32) for _, _, a in
                            pipeline(text, voice=voice_tensor(pipeline, voice_spec), speed=speed)])
    return shimmer(audio) if fx else audio


CANDIDATES = {
    "1_heart_now": "af_heart",
    "2_heart_kore_fx": "af_heart:0.6+af_kore:0.4|fx",
    "3_heart_nicole_fx": "af_heart:0.55+af_nicole:0.45|fx",
    "4_bella_sarah_fx": "af_bella:0.5+af_sarah:0.5|fx",
    "5_heart_emma_fx": "af_heart:0.6+bf_emma:0.4|fx",
}

if __name__ == "__main__":
    import soundfile as sf
    from kokoro import KPipeline
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    pipe = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
    for name, spec in CANDIDATES.items():
        sf.write(out / f"{name}.wav", render(pipe, spec), RATE)
        print("wrote", name, spec)
