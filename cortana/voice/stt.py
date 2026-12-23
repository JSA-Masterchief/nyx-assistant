"""Speech to text with faster-whisper, on the CPU."""
from __future__ import annotations

import threading

import numpy as np

_model = None
_lock = threading.Lock()


def load(name: str = "base.en"):
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=4)
    return _model


def transcribe(audio: np.ndarray, fast: bool = False, hint: str | None = None) -> str:
    """Text of one utterance (16 kHz mono float32). Low-confidence segments
    (noise Whisper would otherwise 'hear' as words) are dropped."""
    model = load()
    segs, _ = model.transcribe(audio.astype(np.float32), language="en", beam_size=1 if fast else 4,
                               vad_filter=False, condition_on_previous_text=False,
                               initial_prompt=hint, without_timestamps=True)
    kept = [s.text for s in segs if s.no_speech_prob < 0.6 and s.avg_logprob > -1.1]
    return " ".join(t.strip() for t in kept).strip()
