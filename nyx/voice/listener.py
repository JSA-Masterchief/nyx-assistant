"""The always-on microphone: a queue of finished utterances, and a level."""
from __future__ import annotations

import queue
import threading
import time

import numpy as np

from .vad import FRAME, RATE, Segmenter


class Listener:
    def __init__(self, on_level=None, device=None):
        self.seg = Segmenter()
        self.on_level = on_level or (lambda v: None)
        self.utterances: queue.Queue = queue.Queue()
        self.frames: queue.Queue = queue.Queue(maxsize=400)
        self.muted = threading.Event()
        self._unmute_at = 0.0
        self.device = device
        self.stream = None
        self.running = False

    def start(self) -> None:
        import sounddevice as sd
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=FRAME,
                                     device=self.device, callback=self._callback)
        self.stream.start()
        self.running = True
        threading.Thread(target=self._loop, daemon=True, name="listener").start()

    def _callback(self, data, _frames, _time, _status) -> None:
        try:
            self.frames.put_nowait(data[:, 0].copy())
        except queue.Full:
            pass

    def mute(self) -> None:
        """While she talks: her own voice must not be heard as a command."""
        self.muted.set()
        self.seg.reset()

    def unmute(self, tail: float = 0.35) -> None:
        self._unmute_at = time.time() + tail      # let the room's echo die down first
        self.muted.clear()

    def clear(self) -> None:
        while not self.utterances.empty():
            try:
                self.utterances.get_nowait()
            except queue.Empty:
                break

    def _loop(self) -> None:
        last_level = 0.0
        while self.running:
            try:
                frame = self.frames.get(timeout=0.5)
            except queue.Empty:
                continue
            if self.muted.is_set() or time.time() < self._unmute_at:
                continue
            utt = self.seg.push(frame)
            if abs(self.seg.level - last_level) > 0.02:
                last_level = self.seg.level
                self.on_level(last_level)
            if utt is not None:
                self.utterances.put(utt)

    def next(self, timeout: float | None = None) -> np.ndarray | None:
        try:
            return self.utterances.get(timeout=timeout)
        except queue.Empty:
            return None

    def stop(self) -> None:
        self.running = False
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
