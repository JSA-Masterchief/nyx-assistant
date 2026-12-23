"""The running assistant: wires the agent to the microphone, her voice, the
hologram window and the reminder clock, and keeps one state everyone sees:

    booting -> idle -> listening -> thinking -> speaking -> idle
                                        \\-> confirm (waiting for a yes or no)
"""
from __future__ import annotations

import datetime as dt
import functools
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time

from . import tools
from .agent import Agent
from .config import Config
from .llm import Ollama
from .memory import Memory
from .registry import REGISTRY
from .safety import AuditLog, parse_yes_no

# Her 3D model: the "avaturn" avatar from github.com/met4citizen/TalkingHead
# (made with Avaturn, for non-commercial use). Not stored in this repo:
# downloaded once from a pinned commit and cached in the data folder.
AVATAR_URL = ("https://cdn.jsdelivr.net/gh/met4citizen/TalkingHead@7dfb8c08d76ade04d399c9f93347d606cfa426f1"
              "/avatars/avaturn.glb")

FOLLOW_UP_S = 6.0          # after she answers, you can reply without saying her name
COMMAND_WAIT_S = 8.0       # after "Cortana..." alone, how long she waits for the rest
CONFIRM_WAIT_S = 15.0


log = logging.getLogger("cortana")


def resilient(fn):
    """Keep a background loop alive: log the error and carry on."""
    @functools.wraps(fn)
    def run(self, *a, **k):
        while self.running:
            try:
                return fn(self, *a, **k)
            except Exception:
                log.exception("%s crashed; restarting it", fn.__name__)
                time.sleep(1)
    return run


def _ink(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if sys.stdout.isatty() else text


class Cortana:
    def __init__(self, config: Config, ui: bool = True, voice: bool = True, wake: bool = True):
        self.c, self.use_ui, self.use_voice, self.use_wake = config, ui, voice, wake
        config.data_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(config.data_dir / "cortana.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        self.memory = Memory(config.db_path)
        self.memory.start_session()
        self.audit = AuditLog(config.audit_path)
        tools.CTX.memory, tools.CTX.config = self.memory, config
        self.llm = Ollama(config)
        from .ui.server import Bus
        self.bus = Bus()
        self.agent = Agent(self.llm, REGISTRY, self.memory, confirm=self.confirm, audit=self.audit,
                           on_event=self.bus.emit, max_steps=config.max_tool_steps,
                           history=config.history_messages)
        self.state = "booting"
        self.inputs: queue.Queue = queue.Queue()
        self.answers: queue.Queue = queue.Queue()
        self.mode = "wake"                     # what the next utterance is: wake | command | confirm | busy
        self.follow_until = 0.0
        self.speaker = self.listener = self.server = self.window = None
        self.running = True

    # ------------------------------------------------------------ shared state
    def set_state(self, s: str) -> None:
        if s != self.state:
            self.state = s
            self.bus.emit({"type": "state", "state": s})

    def show(self, role: str, text: str) -> None:
        self.bus.emit({"type": "transcript", "role": role, "text": text})
        who = _ink("You     ", "2") if role == "user" else _ink("Cortana ", "36;1")
        print(f"{who}{text}", flush=True)

    def hello(self) -> dict:
        return {"state": self.state, "voice": bool(self.use_voice), "wake": self.use_wake,
                "model": self.c.model}

    # ------------------------------------------------------------ speaking
    def say(self, text: str) -> None:
        self.show("cortana", text)
        if self.speaker:
            if self.listener:
                self.listener.mute()
            self.set_state("speaking")
            self.speaker.say(text)

    def finish_speaking(self) -> None:
        if self.speaker:
            self.speaker.wait(timeout=120)
        self.bus.level = 0.0
        if self.listener:
            self.listener.unmute()

    def on_voice_level(self, v: float) -> None:
        if self.state == "speaking":
            self.bus.emit({"type": "level", "v": v})

    def on_mic_level(self, v: float) -> None:
        if self.state in ("listening", "confirm", "idle"):
            self.bus.emit({"type": "level", "v": v})

    def chime(self, kind: str) -> None:
        if self.speaker and self.speaker.stream is not None:
            from .voice.tts import chime
            self.speaker.play(chime(kind))

    # ------------------------------------------------------------ confirmation
    def confirm(self, prompt: str) -> bool:
        """Asked by the agent before a risky action. Only a person can answer:
        a button in the window, a spoken yes/no, or the keyboard in text mode."""
        while not self.answers.empty():
            self.answers.get_nowait()
        self.set_state("confirm")
        if not self.use_ui and not self.use_voice:
            print(_ink(f"Confirm  {prompt}", "33;1"))
            try:
                return input("         Allow? [y/N] ").strip().lower() in ("y", "yes")
            except EOFError:
                return False
        self.say(prompt + (" Say yes or no." if self.use_voice else ""))
        self.finish_speaking()
        self.set_state("confirm")
        self.mode = "confirm"
        try:
            ok = self.answers.get(timeout=CONFIRM_WAIT_S)
        except queue.Empty:
            ok = False
        self.mode = "busy"
        self.bus.emit({"type": "confirm_done", "ok": ok})
        self.set_state("thinking")
        return ok

    # ------------------------------------------------------------ input from the window
    def on_client(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "text" and str(msg.get("text", "")).strip():
            self.inputs.put(str(msg["text"])[:500])
        elif kind == "confirm":
            self.answers.put(bool(msg.get("ok")))
        elif kind == "talk" and self.listener and self.mode in ("wake", "command"):
            self.mode, self.follow_until = "command", time.time() + COMMAND_WAIT_S
            self.chime("wake")
            self.set_state("listening")
        elif kind == "stop":
            if self.speaker:
                self.speaker.stop()
            if self.mode == "confirm":
                self.answers.put(False)

    # ------------------------------------------------------------ the brain's thread
    @resilient
    def worker(self) -> None:
        while self.running:
            try:
                item = self.inputs.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            if isinstance(item, tuple) and item[0] == "announce":
                self.chime("done")
                self.say(item[1])
                self.finish_speaking()
                self.mode = "wake"
                self.set_state("idle")
                continue
            self.mode = "busy"
            self.show("user", item)
            self.set_state("thinking")
            t0 = time.time()
            try:
                self.agent.handle(item, on_sentence=self.say)
            except Exception as e:                        # never let one request kill her
                log.exception("turn failed")
                self.say(f"Something broke on my side: {e.__class__.__name__}.")
            self.audit.write(event="turn", seconds=round(time.time() - t0, 1))
            self.finish_speaking()
            if self.listener:
                self.mode, self.follow_until = "command", time.time() + FOLLOW_UP_S
                self.set_state("listening")
            else:
                self.mode = "wake"
                self.set_state("idle")

    # ------------------------------------------------------------ the ear's thread
    @resilient
    def ear(self) -> None:
        from .voice import stt
        from .voice.wake import find_wake
        while self.running:
            utt = self.listener.next(timeout=0.25)
            now = time.time()
            if self.mode == "command" and now > self.follow_until and self.state == "listening":
                self.mode = "wake"
                self.set_state("idle")
            if utt is None:
                continue
            if self.mode == "busy":
                continue
            log.info("utterance %.1fs in mode %s", len(utt) / 16000, self.mode)
            if self.mode == "confirm":
                heard = stt.transcribe(utt, fast=True)
                answer = parse_yes_no(heard)
                log.info("confirm answer heard %r -> %s", heard, answer)
                if answer is not None:
                    self.answers.put(answer)
                continue
            if self.mode == "command":
                text = stt.transcribe(utt)
                woke, rest = find_wake(text, self.c.wake_word)
                text = rest if woke else text
                if len(text.split()) >= 1 and any(c.isalpha() for c in text):
                    self.mode = "busy"
                    self.inputs.put(text)
                continue
            # waiting for the wake word: check the first 2.5 s cheaply, then hear it all
            head = utt[:40000]
            heard = stt.transcribe(head, fast=True)      # no prompt: a "Cortana" hint makes Whisper drop the word
            woke, rest = find_wake(heard, self.c.wake_word)
            log.info("wake check heard %r -> %s", heard, woke)
            if not woke:
                continue
            if len(utt) > len(head):
                woke2, rest2 = find_wake(stt.transcribe(utt), self.c.wake_word)
                rest = rest2 if woke2 else rest
            if rest and any(c.isalpha() for c in rest):
                self.mode = "busy"
                self.inputs.put(rest)
            else:
                self.chime("wake")
                self.mode, self.follow_until = "command", time.time() + COMMAND_WAIT_S
                self.set_state("listening")

    # ------------------------------------------------------------ reminders
    @resilient
    def clock(self) -> None:
        while self.running:
            for r in self.memory.due_reminders():
                self.bus.emit({"type": "toast", "text": r.text})
                self.inputs.put(("announce", f"Reminder: {r.text}" if "timer" not in r.text.lower() else r.text + "."))
            time.sleep(1)

    # ------------------------------------------------------------ start and stop
    def open_window(self) -> None:
        if os.environ.get("CORTANA_NO_WINDOW"):
            return
        edge = shutil.which("msedge") or next((p for p in (
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p)), None)
        if not edge:
            import webbrowser
            webbrowser.open(self.server.url)
            return
        profile = self.c.data_dir / "window"
        self.window = subprocess.Popen([edge, f"--app={self.server.url}", "--window-size=440,780",
                                        f"--user-data-dir={profile}", "--no-first-run",
                                        "--no-default-browser-check", "--disable-features=Translate"])

    def fetch_avatar(self) -> None:
        """Cache her model locally, once (about 14 MB)."""
        target = self.c.data_dir / "avatar.glb"
        if target.is_file() and target.stat().st_size > 1_000_000:
            return
        try:
            import requests
            tmp = target.with_suffix(".part")
            with requests.get(AVATAR_URL, stream=True, timeout=30) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 16):
                        f.write(chunk)
            if tmp.read_bytes()[:4] != b"glTF":
                raise ValueError("not a glTF file")
            tmp.replace(target)
            log.info("avatar cached at %s", target)
        except Exception:
            log.exception("couldn't cache the avatar; the window will fetch it directly")

    def boot(self) -> None:
        from .tools import apps
        threading.Thread(target=apps.app_index, daemon=True).start()          # index apps early
        ok, why = self.llm.health()
        if not ok:
            print(_ink(f"Warning: {why}", "33"))
        warm = threading.Thread(target=self.llm.warm, args=(self.agent._window(), REGISTRY.schemas()), daemon=True)
        warm.start()
        if self.use_voice:
            from .voice import stt
            from .voice.listener import Listener
            from .voice.tts import Speaker
            self.speaker = Speaker(self.c.voice, self.c.voice_speed, on_level=self.on_voice_level)
            stt.load(self.c.whisper_model)
            self.speaker.load()
            self.listener = Listener(on_level=self.on_mic_level)
            self.listener.start()
            threading.Thread(target=self.ear, daemon=True, name="ear").start()
        warm.join(timeout=240)
        threading.Thread(target=self.worker, daemon=True, name="worker").start()
        threading.Thread(target=self.clock, daemon=True, name="clock").start()
        hour = dt.datetime.now().hour
        part = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
        self.mode = "wake"
        self.set_state("idle")
        if self.use_voice:
            self.say(f"Good {part}. I'm online.")
            self.finish_speaking()
            self.set_state("idle")

    def run(self) -> None:
        if self.use_ui:
            from .ui.server import UIServer
            threading.Thread(target=self.fetch_avatar, daemon=True, name="avatar").start()
            self.server = UIServer(self.bus, self.on_client, self.c.ui_port, hello=self.hello,
                                   avatar=self.c.data_dir / "avatar.glb")
            self.server.start()
            time.sleep(0.4)
            self.open_window()
            print(_ink("Hologram: ", "2") + self.server.url)
        print(_ink("Cortana is starting...", "36"))
        self.boot()
        hint = 'Say "Cortana" and speak' if self.use_voice else "Type to her"
        print(_ink(f"Ready. {hint}. Ctrl+C to quit.", "36"))
        try:
            if not self.use_ui and not self.use_voice:
                self.repl()
            else:
                while self.running:
                    time.sleep(0.5)
                    if self.window is not None and self.window.poll() is not None and not self.bus.clients:
                        break                  # the hologram window was closed: shut down too
        except KeyboardInterrupt:
            pass
        self.shutdown()

    def repl(self) -> None:
        while self.running:
            try:
                text = input(_ink("You     ", "2"))
            except (EOFError, KeyboardInterrupt):
                break
            if text.strip().lower() in ("quit", "exit", "goodbye", "bye"):
                break
            if text.strip():
                self.agent.handle(text, on_sentence=lambda s: print(_ink("Cortana ", "36;1") + s, flush=True))

    def shutdown(self) -> None:
        if getattr(self, "_down", False):
            return
        self._down = True
        self.running = False
        self.inputs.put(None)
        for part in (self.listener, self.speaker):
            try:
                part and (part.stop() if part is self.listener else part.close())
            except Exception:
                pass
        if self.server:
            self.server.stop()
        if self.window is not None and self.window.poll() is None:
            self._close_window()
        self.memory.close()
        print(_ink("Cortana offline.", "36"))

    def _close_window(self) -> None:
        """Close the window's browser, every process of it, not just the launcher."""
        import psutil
        profile = str(self.c.data_dir / "window").lower()
        for p in psutil.process_iter(["name", "cmdline"]):
            try:
                if "msedge" in (p.info["name"] or "").lower() and profile in " ".join(p.info["cmdline"] or []).lower():
                    p.terminate()
            except psutil.Error:
                pass
