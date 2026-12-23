"""Her voice: Kokoro speech synthesis, played as a stream.

Sentences are queued as soon as they exist; a worker synthesises them while
the previous one is playing, and the output callback reports a live
loudness level that drives the hologram's mouth and glow.
"""
from __future__ import annotations

import queue
import re
import threading

import numpy as np

RATE = 24000


def speakable(text: str) -> str:
    t = re.sub(r"https?://\S+", "a link", text)
    t = re.sub(r"[*_`#<>\[\]{}|]", "", t)
    t = t.replace("°C", " degrees").replace("°", " degrees").replace("%", " percent")
    return re.sub(r"\s+", " ", t).strip()


def chime(kind: str = "wake") -> np.ndarray:
    """Short synthesised tones: rising for wake, falling for done."""
    notes = {"wake": (880, 1318.5), "done": (1046.5, 784), "error": (440, 330)}[kind]
    out = []
    for f in notes:
        t = np.arange(int(RATE * 0.09)) / RATE
        env = np.minimum(1, t / 0.008) * np.exp(-t * 28)
        out.append(0.22 * env * (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)))
    return np.concatenate(out).astype(np.float32)


class Speaker:
    def __init__(self, voice: str = "af_heart", speed: float = 0.98, on_level=None):
        self.voice, self.speed = voice, speed
        self.on_level = on_level or (lambda v: None)
        self.texts: queue.Queue = queue.Queue()
        self.audio: queue.Queue = queue.Queue()
        self._buf = np.zeros(0, np.float32)
        self._pending = 0                       # items queued but not fully played
        self._lock = threading.Lock()
        self._idle = threading.Event()
        self._idle.set()
        self._gen = 0                           # bumped by stop() to drop queued speech
        self.pipeline = None
        self.stream = None
        threading.Thread(target=self._synth_loop, daemon=True, name="tts").start()

    def load(self) -> None:
        if self.pipeline is None:
            import torch
            torch.set_num_threads(3)            # leave cores for the language model
            from kokoro import KPipeline
            self.pipeline = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
        if self.stream is None:
            import sounddevice as sd
            self.stream = sd.OutputStream(samplerate=RATE, channels=1, dtype="float32",
                                          blocksize=1024, callback=self._callback)
            self.stream.start()

    @property
    def speaking(self) -> bool:
        return not self._idle.is_set()

    def _add(self, n: int) -> None:
        with self._lock:
            self._pending += n
            if self._pending > 0:
                self._idle.clear()
            else:
                self._pending = 0
                self._idle.set()

    def say(self, text: str) -> None:
        t = speakable(text)
        if t:
            self._add(1)
            self.texts.put((self._gen, t))

    def play(self, samples: np.ndarray) -> None:
        self._add(1)
        self.audio.put((self._gen, samples, True))

    def wait(self, timeout: float | None = None) -> bool:
        return self._idle.wait(timeout)

    def stop(self) -> None:
        self._gen += 1
        for q in (self.texts, self.audio):
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
        with self._lock:
            self._buf = np.zeros(0, np.float32)
            self._pending = 0
            self._idle.set()
        self.on_level(0.0)

    def _synth_loop(self) -> None:
        while True:
            gen, text = self.texts.get()
            if gen != self._gen:
                continue
            try:
                self.load()
                parts = [np.asarray(a, np.float32) for _, _, a in
                         self.pipeline(text, voice=self.voice, speed=self.speed) if a is not None]
                audio = np.concatenate(parts) if parts else np.zeros(0, np.float32)
            except Exception:
                audio = np.zeros(0, np.float32)
            if gen == self._gen:
                self.audio.put((gen, audio, True))
            else:
                self._add(-1)

    def _callback(self, out, frames, _time, _status) -> None:
        with self._lock:
            while len(self._buf) < frames:
                try:
                    gen, chunk, last = self.audio.get_nowait()
                except queue.Empty:
                    break
                if gen != self._gen:
                    continue
                gap = np.zeros(int(RATE * 0.06), np.float32)          # breath between sentences
                self._buf = np.concatenate([self._buf, chunk, gap])
                self._pending -= 1
            n = min(frames, len(self._buf))
            out[:n, 0] = self._buf[:n]
            out[n:, 0] = 0
            self._buf = self._buf[n:]
            done = len(self._buf) == 0 and self._pending <= 0 and self.texts.empty()
        level = float(np.sqrt(np.mean(np.square(out[:, 0])))) if n else 0.0
        self.on_level(min(1.0, level * 6))
        if done and not self._idle.is_set():
            self._idle.set()

    def close(self) -> None:
        self.stop()
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
