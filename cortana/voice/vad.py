"""Finds where speech starts and stops in a live microphone stream.

An energy detector with an adaptive noise floor: cheap enough to run all the
time (Whisper only runs on the stretches it hands over), and it ends a
recording when you stop talking instead of after a fixed 15 seconds.
"""
from __future__ import annotations

from collections import deque

import numpy as np

RATE = 16000
FRAME = 480                      # 30 ms


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x), dtype=np.float64))) if len(x) else 0.0


class Segmenter:
    def __init__(self, start_frames: int = 3, end_ms: int = 750, max_s: float = 15.0,
                 min_ms: int = 300, pre_ms: int = 300, ratio: float = 3.0, floor_min: float = 0.004):
        self.start_frames, self.ratio, self.floor_min = start_frames, ratio, floor_min
        self.end_frames = end_ms // 30
        self.max_frames = int(max_s * 1000 // 30)
        self.min_frames = min_ms // 30
        self.pre: deque = deque(maxlen=pre_ms // 30)
        self.floor = 0.01
        self.frames: list[np.ndarray] = []
        self.loud, self.quiet = 0, 0
        self.active = False
        self.level = 0.0                          # 0..1, for the hologram

    @property
    def threshold(self) -> float:
        return max(self.floor * self.ratio, self.floor_min)

    def reset(self) -> None:
        self.frames, self.loud, self.quiet, self.active = [], 0, 0, False
        self.pre.clear()

    def push(self, frame: np.ndarray) -> np.ndarray | None:
        """Feed one 30 ms frame; returns a finished utterance or None."""
        e = rms(frame)
        self.level = min(1.0, (e / 0.08) ** 0.6)
        speech = e > self.threshold
        if not self.active:
            if not speech:          # learn the room's background level while nobody talks
                self.floor = 0.95 * self.floor + 0.05 * e
            self.pre.append(frame)
            self.loud = self.loud + 1 if speech else 0
            if self.loud >= self.start_frames:
                self.active, self.quiet = True, 0
                self.frames = list(self.pre)
            return None
        self.frames.append(frame)
        self.quiet = 0 if speech else self.quiet + 1
        if self.quiet >= self.end_frames or len(self.frames) >= self.max_frames:
            voiced = len(self.frames) - self.quiet
            out = np.concatenate(self.frames) if voiced >= self.min_frames else None
            self.reset()
            return out
        return None
