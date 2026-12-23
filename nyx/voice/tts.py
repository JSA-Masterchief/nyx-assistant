"""Her voice: Kokoro speech synthesis, played as a stream.

Sentences are queued as soon as they exist; a worker synthesises them while
the previous one is playing, and the output callback reports a live
loudness level that drives the hologram's mouth and glow.
"""
from __future__ import annotations

import queue
import random
import re
import threading

import numpy as np

RATE = 24000


# ------------------------------------------------------------ her delivery
# The voice is a blend of Kokoro's stock voices (no real person is cloned)
# with a subtle synthetic shimmer. Delivery follows the punctuation and the
# mood of each sentence: pauses at stops, dashes and trailing dots, a lift on
# questions, brightness on exclamations, a softer, lower tone on sincere lines.

_PAUSE = {".": 0.34, "!": 0.32, "?": 0.38, "...": 0.6, "-": 0.24, ",": 0.0}
_SINCERE = re.compile(r"\b(sorry|miss you|promise|thank you|proud of you|i'm here|always|goodbye|take care|be careful)\b", re.I)


def phrases(text: str) -> list[tuple[str, str]]:
    """(phrase, what ends it): sentences, plus breaks at trailing dots and dashes."""
    t = text.replace("\u2026", "...").replace("\u2014", " - ").replace("--", " - ")
    out = []
    for m in re.finditer(r"(.+?)(\.\.\.|[.!?]+|\s-\s|$)", t, re.S):
        body, end = m.group(1).strip(), m.group(2).strip()
        if not body:
            continue
        mark = "..." if end == "..." else "-" if end == "-" else (end[-1] if end else ".")
        out.append((body + ("..." if mark == "..." else end if end and mark != "-" else ""), mark))
    return out


_URGENT = re.compile(r"\b(now|hurry|quick|get down|watch out|careful|move|run|go|stop|look out|incoming)\b", re.I)
_TEASE = re.compile(r"\b(miss me|sleep well|really|seriously|you sure|admit it|didn't you|right|try not to|you're welcome|"
                    r"obviously|of course|as if|nice try|cute|show-?off|again)\b", re.I)
_WH = re.compile(r"^\s*(what|where|when|why|how|who|which)\b", re.I)
_EMPH = {"never", "always", "really", "so", "very", "exactly", "all", "nothing", "everything", "every", "now", "not",
         "too", "absolutely", "definitely", "only", "ever", "no", "yes", "must", "best", "worst", "first", "last",
         "everyone", "anyone", "nobody", "alone", "together", "promise", "trust", "careful", "miss", "proud", "sorry"}
_FUNCTION = set("a an the and or but of to in on at for with by from as is are was were be been am i you he she it we they "
                "me him her us them my your his its our their this that these those do does did have has had will would "
                "can could should shall may might just than then there here up out about into over".split())

# per mood: base pitch, pace, loudness, how much of the firmer voice to blend in, and the pitch contour over the line
_STYLE = {
    "statement": dict(pitch=1.0, speed=1.0, gain=1.0, firm=0.4),
    "question": dict(pitch=1.0, speed=1.02, gain=1.0, firm=0.4),
    "wh": dict(pitch=1.005, speed=1.02, gain=1.0, firm=0.4),
    "tease": dict(pitch=1.005, speed=0.96, gain=1.0, firm=0.38),
    "urgent": dict(pitch=1.015, speed=1.07, gain=1.1, firm=0.45),
    "sincere": dict(pitch=0.99, speed=0.9, gain=0.86, firm=0.36),
    "trailing": dict(pitch=0.995, speed=0.88, gain=0.9, firm=0.38),
}

# Pitch is moved by resampling, which also moves the voice's formants: past a
# few percent she starts to sound thick (lower) or thin and squeaky (higher).
# The melody always stays inside this band.
PITCH_MIN, PITCH_MAX = 0.97, 1.04


def _contour(mood: str, u: np.ndarray) -> np.ndarray:
    """Pitch multiplier along a line (u runs 0..1): the melody of the sentence."""
    s = np.clip
    if mood == "question":                          # flat, then a rise at the end
        return 1 + 0.035 * s((u - 0.6) / 0.4, 0, 1) ** 1.6
    if mood == "wh":                                # starts up, settles down
        return 1.015 - 0.03 * u
    if mood == "tease":                             # a small dip, a curl up at the end
        return 1 - 0.015 * np.sin(np.pi * s(u / 0.7, 0, 1)) + 0.03 * s((u - 0.7) / 0.3, 0, 1) ** 1.4
    if mood == "urgent":                            # up, dropping at the end
        return 1.02 - 0.025 * u ** 1.5
    if mood == "sincere":                           # gently falling
        return 1.0 - 0.02 * u
    if mood == "trailing":                          # sinking away
        return 1.0 - 0.025 * u ** 1.2
    if mood == "continue":                          # mid-thought: holds, then lifts a little at the comma
        return 1 + 0.02 * s((u - 0.65) / 0.35, 0, 1) ** 1.5
    return 1 + 0.012 * s(u / 0.25, 0, 1) - 0.025 * s((u - 0.7) / 0.3, 0, 1)   # statement: up a touch, lands down


def mood_of(phrase: str, mark: str) -> str:
    if mark == "...":
        return "trailing"
    if _SINCERE.search(phrase):
        return "sincere"
    if mark == "!" or _URGENT.search(phrase) and len(phrase.split()) <= 6:
        return "urgent"
    if mark == "?":
        return "tease" if _TEASE.search(phrase) else "wh" if _WH.search(phrase) else "question"
    if _TEASE.search(phrase):
        return "tease"
    return "statement"


def emphasis(phrase: str, mood: str) -> tuple[str, set[str]]:
    """Mark the word(s) she leans on: stress them for Kokoro, and return them
    so their pitch and loudness can be lifted."""
    words = re.findall(r"[A-Za-z']+", phrase)
    picked = {w.lower() for w in words if w.lower() in _EMPH or (w.isupper() and len(w) > 1)}
    if mood == "tease":
        picked |= {w.lower() for w in words if w.lower() in ("me", "you")}
    if not picked:                                  # land the point on the last content word
        content = [w for w in words if w.lower() not in _FUNCTION and w.lower() != "chief"]
        if content:
            picked.add(content[-1].lower())
    marked = re.sub(r"[A-Za-z']+", lambda m: f"[{m.group(0)}](+2)" if m.group(0).lower() in picked
                    and m.group(0).lower() in ("me", "you", "not", "no", "so", "all", "too") else m.group(0), phrase)
    return marked, picked


def prosody(phrase: str, mark: str, rng=random) -> tuple[float, float]:
    """(average pitch, pace) of a phrase: kept for the simple path and tests."""
    st = _STYLE[mood_of(phrase, mark)]
    return st["pitch"] * (1 + rng.uniform(-0.012, 0.012)), st["speed"] * (1 + rng.uniform(-0.02, 0.02))


def warp(x: np.ndarray, pitch: np.ndarray) -> np.ndarray:
    """Read the audio faster where the pitch should be higher (a time-varying
    resample): the melody of the line. pitch has one value per sample."""
    t_out = np.cumsum(1.0 / pitch)
    n = int(t_out[-1])
    if n < 2:
        return x
    return np.interp(np.arange(n), t_out, x).astype(np.float32)


def breath(rng=random) -> np.ndarray:
    """A soft intake of breath: band-limited noise with a gentle swell."""
    from scipy.signal import butter, lfilter
    n = int(RATE * rng.uniform(0.13, 0.19))
    b, a = butter(2, [350 / (RATE / 2), 2600 / (RATE / 2)], "band")
    noise = lfilter(b, a, np.random.default_rng().normal(0, 1, n)).astype(np.float32)
    env = np.sin(np.linspace(0, np.pi, n)) ** 1.5
    return (noise / (np.abs(noise).max() + 1e-6) * env * 0.022).astype(np.float32)


_IR = None


def _room_ir() -> np.ndarray:
    """A small, soft room: diffuse decaying noise (no discrete echoes), darker as it fades."""
    global _IR
    if _IR is None:
        from scipy.signal import butter, lfilter
        n = int(RATE * 0.45)
        t = np.arange(n) / RATE
        noise = np.random.default_rng(7).normal(0, 1, n)
        b, a = butter(1, 3200 / (RATE / 2))
        ir = lfilter(b, a, noise) * np.exp(-t / 0.085)             # ~0.4 s to fade away
        ir[: int(0.008 * RATE)] = 0                                 # a few ms before the room answers
        _IR = (ir / np.sqrt(np.sum(ir ** 2))).astype(np.float32)
    return _IR


def shimmer(x: np.ndarray, amount: float = 1.0) -> np.ndarray:
    """Her finish: a little air on top, a soft room whose decay carries each
    word into the pause after it (so she never stops dead), and a faint room
    tone so pauses are never digital silence."""
    from scipy.signal import butter, fftconvolve, lfilter
    if not len(x):
        return x
    dry = x.astype(np.float32)
    b, a = butter(2, 6000 / (RATE / 2), "high")
    dry = dry + 0.1 * amount * lfilter(b, a, dry).astype(np.float32)
    wet = fftconvolve(dry, _room_ir())[: dry.size + int(0.3 * RATE)].astype(np.float32)
    out = np.zeros(wet.size, np.float32)
    out[: dry.size] = dry
    out += 0.16 * amount * wet
    tone = np.random.default_rng().normal(0, 1, out.size).astype(np.float32)
    b, a = butter(1, 900 / (RATE / 2))
    tone = lfilter(b, a, tone).astype(np.float32)
    out += tone / (np.abs(tone).max() + 1e-6) * 0.0016               # about -55 dB of room
    peak = np.abs(out).max()
    return (out / peak * 0.9 if peak > 0 else out).astype(np.float32)


# Names she'd otherwise split ("WhatsApp" -> "Whats Apps"): one word, one stress.
PRONOUNCE = {"whatsapp": "wˈʌtsæp", "linkedin": "lˈɪŋktˌɪn", "chatgpt": "ʧˈæt ʤˌi pˌi tˈi"}


def pronounceable(text: str) -> str:
    """CamelCase brand names read as single words, with known ones spelled
    out phonetically for Kokoro."""
    def fix(m):
        word, tail = m.group(1), m.group(2) or ""
        key = word.lower()
        if key in PRONOUNCE:
            ph = PRONOUNCE[key] + ("s" if tail.lower() in ("'s", "s") else "")
            return f"[{word}{tail}](/{ph}/)"
        if re.search(r"[a-z][A-Z]", word):                     # YouTube -> Youtube, PowerPoint -> Powerpoint
            return word[0] + word[1:].lower() + tail
        return word + tail
    return re.sub(r"\b([A-Za-z][A-Za-z]+?)('s|s)?\b", fix, text)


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
    def __init__(self, voice: str = "af_heart:0.6+af_kore:0.4|fx", speed: float = 0.95, on_level=None):
        spec, _, fx = voice.partition("|")
        self.voice, self.fx, self.speed = spec, bool(fx), speed
        self._voice_tensor = None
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
                audio = self.render(text)
            except Exception:
                audio = np.zeros(0, np.float32)
            if gen == self._gen:
                self.audio.put((gen, audio, True))
            else:
                self._add(-1)

    def _voice(self):
        """The voice: one of Kokoro's, or a weighted blend like 'af_heart:0.6+af_kore:0.4'."""
        if self._voice_tensor is None:
            parts = []
            for item in self.voice.split("+"):
                name, _, w = item.partition(":")
                parts.append((self.pipeline.load_voice(name.strip()), float(w or 1)))
            total = sum(w for _, w in parts)
            self._voice_tensor = sum(v * (w / total) for v, w in parts) if len(parts) > 1 else parts[0][0]
        return self._voice_tensor

    def _blend(self, firm: float):
        """Her base blend with more or less of the firmer voice, per mood."""
        key = round(firm, 2)
        cache = self.__dict__.setdefault("_blends", {})
        if key not in cache:
            names = [i.partition(":")[0].strip() for i in self.voice.split("+")]
            if len(names) >= 2:
                soft, hard = self.pipeline.load_voice(names[0]), self.pipeline.load_voice(names[1])
                cache[key] = soft * (1 - firm) + hard * firm
            else:
                cache[key] = self._voice()
        return cache[key]

    def render(self, text: str) -> np.ndarray:
        """Speak a reply clause by clause. Kokoro says each clause as a whole
        utterance, so every one ends with its own natural fall-off, then the
        clauses are joined with real pauses. Nothing is cut or faded by hand."""
        clauses = []
        for phrase, mark in phrases(text):
            mood = mood_of(phrase, mark)
            bits = [b.strip() for b in re.split(r",\s+", phrase) if b.strip()]     # "1,000" stays whole
            # never leave a single word on its own ("Chief," / "Well,"): said alone,
            # Kokoro reads it like a one-word sentence. Keep it with its neighbour.
            joined = []
            for bit in bits:
                if joined and (len(joined[-1].split()) < 2 or len(bit.split()) < 2):
                    joined[-1] = joined[-1] + ", " + bit
                else:
                    joined.append(bit)
            bits = joined
            for i, bit in enumerate(bits):
                last = i == len(bits) - 1
                prev_word = re.findall(r"[A-Za-z']+", bit)[-1:] or [""]
                if last:
                    pause = {"?": 0.5, "!": 0.4, "...": 0.65, "-": 0.3}.get(mark, 0.45)
                else:
                    bit = bit.rstrip(",") + ","
                    pause = 0.32 if prev_word[0].lower() in ("chief", "well", "so", "oh", "look") else 0.28
                clauses.append((bit, mood, pause, last, i))
        out = []
        for n, (clause, mood, pause, final, k) in enumerate(clauses):
            st = _STYLE[mood]
            marked, leaned = emphasis(clause, mood)
            # the melody of this clause: the mood's shape at the end of a sentence,
            # a small lift when the thought continues after a comma, and a gentle
            # drift down over the course of a sentence
            shape = mood if final else "continue"
            level = st["pitch"] * (1 - 0.008 * k) * (1 + random.uniform(-0.008, 0.008))
            u = np.linspace(0, 1, 64)
            mean_inv = float(np.mean(1 / np.clip(_contour(shape, u) * level, PITCH_MIN, PITCH_MAX)))
            speed = self.speed * st["speed"] * (1 + random.uniform(-0.015, 0.015)) * mean_inv
            audio, words, off = [], [], 0
            for r in self.pipeline(pronounceable(marked), voice=self._blend(st["firm"]), speed=speed):
                if r.audio is None:
                    continue
                a = np.asarray(r.audio, np.float32)
                for t in (r.tokens or []):
                    if t.start_ts is not None and re.match(r"[A-Za-z']+$", t.text):
                        words.append((t.text.lower(), off + int(t.start_ts * RATE), off + int((t.end_ts or t.start_ts) * RATE)))
                audio.append(a); off += a.size
            if not audio:
                continue
            x = np.concatenate(audio)
            # trim only true silence at the edges; the word's natural decay stays
            env = np.convolve(np.abs(x), np.ones(240, np.float32) / 240, mode="same")
            floor = env.max() * 10 ** (-55 / 20)
            loud = np.nonzero(env > floor)[0]
            cut = 0
            if loud.size:
                cut = max(0, loud[0] - int(0.01 * RATE))
                x = x[cut:min(x.size, loud[-1] + int(0.04 * RATE))]
            m = x.size
            pos = np.arange(m) / max(1, m - 1)
            pitch = _contour(shape, pos) * level
            gain = np.full(m, st["gain"], np.float32)
            idx = np.arange(m)
            for w, s0, s1 in words:                          # lean on the key word, smoothly
                if w in leaned:
                    c, wd = (s0 + s1) / 2 - cut, max(1.0, (s1 - s0) * 0.6)
                    bump = np.exp(-((idx - c) / wd) ** 2)
                    pitch = pitch * (1 + 0.02 * bump)
                    gain = gain * (1 + 0.25 * bump)
            x = warp(x * gain, np.clip(pitch, PITCH_MIN, PITCH_MAX))
            if n == 0 and len(clause.split()) >= 7 and mood != "urgent":
                out += [breath(), np.zeros(int(RATE * 0.05), np.float32)]
            out.append(x.astype(np.float32))
            if n < len(clauses) - 1:
                out.append(np.zeros(int(RATE * pause), np.float32))
        y = np.concatenate(out) if out else np.zeros(0, np.float32)
        return shimmer(y) if self.fx and len(y) else y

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
