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
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import tools
from .agent import Agent
from .config import Config, migrate_old_data
from .llm import make_llm
from .memory import Memory
from .registry import REGISTRY
from .safety import AuditLog, parse_yes_no
from . import personality

# After a job, put the person back on the window they were using.
#   smart  - unless the job was to open something they asked for (they want to see it)
#   always - every time   |   never - leave focus wherever the job left it
RETURN_MODE = os.environ.get("NYX_RETURN", "smart")
OPENERS = {"open_app", "browse", "files", "window", "browser_tab", "play", "message", "settings"}

ACK_AFTER_S = 2.5          # no answer by then: a quick "One sec, Chief."
FOLLOW_UP_S = 4.5          # after a spoken request, you can reply without saying her name
# things people say to each other, or to themselves, that aren't requests
THROWAWAY = re.compile(r"^\W*(ok(ay)?|yeah|yep|yes|no|nope|hmm+|mm+|uh+|um+|cool|nice|good|great|alright|right|sure|thanks?|thank you|wow|oh|ah|haha+|lol|bye|wait)\W*$", re.I)
COMMAND_WAIT_S = 8.0       # after her name alone, how long she waits for the rest
CONFIRM_WAIT_S = 15.0


log = logging.getLogger("nyx")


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


class Nyx:
    def __init__(self, config: Config, ui: bool = True, voice: bool = True, wake: bool = True):
        self.c, self.use_ui, self.use_voice, self.use_wake = config, ui, voice, wake
        migrate_old_data(config.data_dir)
        config.data_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(config.data_dir / "nyx.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        self.memory = Memory(config.db_path)
        self.memory.start_session()
        self.audit = AuditLog(config.audit_path)
        tools.CTX.memory, tools.CTX.config = self.memory, config
        tools.CTX.return_focus = lambda: self.return_to(self.user_window)
        tools.CTX.user_window = lambda: self.user_window
        self.llm = make_llm(config)
        from .ui.server import Bus
        self.bus = Bus()
        self.agent = Agent(self.llm, REGISTRY, self.memory, confirm=self.confirm, audit=self.audit,
                           on_event=self.on_agent_event, max_steps=config.max_tool_steps,
                           history=config.history_messages)
        self.state = "booting"
        self.inputs: queue.Queue = queue.Queue()
        self.answers: queue.Queue = queue.Queue()
        self.mode = "wake"                     # what the next utterance is: wake | command | confirm | busy
        self.follow_until = 0.0
        self.speaker = self.listener = self.server = self.window = None
        self.running = True
        self.user_window = None                 # the last window the person was using (not hers)
        self.spoken_request = False             # was the current request said out loud?
        self.turn_opened = False
        self.working = None                     # set once a tool actually starts in this turn

    # ------------------------------------------------------------ shared state
    def set_state(self, s: str) -> None:
        if s != self.state:
            self.state = s
            self.bus.emit({"type": "state", "state": s})

    def show(self, role: str, text: str) -> None:
        self.bus.emit({"type": "transcript", "role": role, "text": text})
        who = _ink("You     ", "2") if role == "user" else _ink(f"{self.c.name:<8}", "36;1")
        print(f"{who}{text}", flush=True)

    def hello(self) -> dict:
        return {"state": self.state, "voice": bool(self.use_voice), "wake": self.use_wake, "name": self.c.name,
                "model": self.c.model}

    # ------------------------------------------------------------ speaking
    def say(self, text: str) -> None:
        self.show("nyx", text)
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
        self.say(personality.pick("confirm", personality.CONFIRM, prompt=prompt) if self.use_voice else prompt)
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
            self.spoken_request = False
            self.inputs.put(str(msg["text"])[:500])
        elif kind == "confirm":
            self.answers.put(bool(msg.get("ok")))
        elif kind == "talk" and self.listener and self.mode in ("wake", "command"):
            self.spoken_request = True
            self.mode, self.follow_until = "command", time.time() + COMMAND_WAIT_S
            self.chime("wake")
            self.set_state("listening")
        elif kind == "stop":
            if self.speaker:
                self.speaker.stop()
            if self.mode == "confirm":
                self.answers.put(False)

    def on_agent_event(self, event: dict) -> None:
        if event.get("type") == "tool" and event.get("status") == "ok" and event.get("name") in OPENERS:
            self.turn_opened = True
        if event.get("type") == "tool" and event.get("status") == "running" and self.working is not None:
            self.working.set()
        self.bus.emit(event)

    # ------------------------------------------------------------ whose window is it
    @resilient
    def focus_watch(self) -> None:
        """Remember the last window the person was in (not one of hers)."""
        import psutil
        import win32gui
        import win32process
        import win32api
        mine = {os.getpid()}
        fullscreen = False
        while self.running:
            try:                                    # a fullscreen app (video, game): the bar steps aside
                fg = win32gui.GetForegroundWindow()
                cls = win32gui.GetClassName(fg) if fg else ""
                rect = win32gui.GetWindowRect(fg) if fg else (0, 0, 0, 0)
                mon = win32api.GetMonitorInfo(win32api.MonitorFromWindow(fg, 2))["Monitor"] if fg else None
                now_full = bool(mon) and tuple(rect) == tuple(mon) and cls not in ("Progman", "WorkerW", "Shell_TrayWnd")
                if now_full != fullscreen:
                    fullscreen = now_full
                    self.bus.emit({"type": "fullscreen", "on": now_full})
            except Exception:
                pass
            try:
                hwnd = win32gui.GetForegroundWindow()
                pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                name = psutil.Process(pid).name().lower() if pid else ""
                if hwnd and pid not in mine and name != "electron.exe" and win32gui.GetWindowText(hwnd).strip():
                    self.user_window = hwnd
            except Exception:
                pass
            time.sleep(0.4)

    def return_to(self, hwnd) -> None:
        """Bring their window back to the front."""
        import win32con
        import win32gui
        try:
            if not hwnd or not win32gui.IsWindow(hwnd) or win32gui.GetForegroundWindow() == hwnd:
                return
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            import ctypes
            ctypes.windll.user32.keybd_event(0x12, 0, 0, 0)          # a tap of Alt: Windows then allows the switch
            ctypes.windll.user32.keybd_event(0x12, 0, 2, 0)
            win32gui.SetForegroundWindow(hwnd)
            log.info("returned focus to %r", win32gui.GetWindowText(hwnd))
        except Exception:
            log.exception("couldn't return focus")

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
            origin, self.turn_opened = self.user_window, False
            self.show("user", item)
            self.set_state("thinking")
            t0 = time.time()
            # if the answer isn't ready quickly, acknowledge first: silence feels slower than it is
            answered = threading.Event()
            self.working = working = threading.Event()

            def first_words(sentence, _say=self.say):
                answered.set()
                _say(sentence)

            def acknowledge():
                # only when she is actually doing something slow, never for a chat reply
                if not working.wait(60) or answered.is_set():
                    return
                if not answered.wait(ACK_AFTER_S) and self.speaker and self.running:
                    self.say(personality.pick("ack", personality.ACK))
            threading.Thread(target=acknowledge, daemon=True).start()
            try:
                self.agent.handle(item, on_sentence=first_words)
            except Exception:                             # never let one request kill her
                log.exception("turn failed")
                self.say(personality.pick("broken", personality.BROKEN))
            answered.set()
            self.audit.write(event="turn", seconds=round(time.time() - t0, 1))
            self.finish_speaking()
            if RETURN_MODE == "always" or (RETURN_MODE == "smart" and not self.turn_opened):
                self.return_to(origin)
            if self.listener and self.spoken_request:     # a follow-up only makes sense after talking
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
                if THROWAWAY.match(text) and not woke:
                    log.info("ignored %r in the follow-up window", text)
                    continue
                if any(c.isalpha() for c in text):
                    self.mode = "busy"
                    self.spoken_request = True
                    self.inputs.put(text)
                continue
            # waiting for the wake word: check the first 2.5 s cheaply, then hear it all
            head = utt[:40000]
            heard = stt.transcribe(head, fast=True)      # no prompt: a hint with her name makes Whisper drop the word
            woke, rest = find_wake(heard, self.c.wake_word)
            log.info("wake check heard %r -> %s", heard, woke)
            if not woke:
                continue
            if len(utt) > len(head):
                woke2, rest2 = find_wake(stt.transcribe(utt), self.c.wake_word)
                rest = rest2 if woke2 else rest
            if rest and any(c.isalpha() for c in rest):
                self.mode = "busy"
                self.spoken_request = True
                self.inputs.put(rest)
            else:
                # her name on its own: she answers, then listens
                self.mode = "busy"
                self.say(personality.pick("wake", personality.WAKE))
                self.finish_speaking()
                self.mode, self.follow_until = "command", time.time() + COMMAND_WAIT_S
                self.set_state("listening")

    # ------------------------------------------------------------ reminders
    @resilient
    def clock(self) -> None:
        while self.running:
            for r in self.memory.due_reminders():
                self.bus.emit({"type": "toast", "text": r.text})
                line = (personality.pick("timer", personality.TIMER_DONE) if "timer" in r.text.lower()
                        else personality.pick("reminder", personality.REMINDER, text=r.text.rstrip(".")))
                self.inputs.put(("announce", line))
            time.sleep(1)

    # ------------------------------------------------------------ start and stop
    def open_window(self) -> None:
        if os.environ.get("NYX_NO_WINDOW"):
            return
        # Preferred: the desktop overlay (transparent, always on top; see desktop/).
        desktop = Path(__file__).resolve().parent.parent / "desktop"
        electron = desktop / "node_modules" / "electron" / "dist" / "electron.exe"
        if electron.exists() and os.environ.get("NYX_WINDOW", "overlay") == "overlay":
            env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}   # set inside VS Code; it
            args = [str(electron), str(desktop), self.server.url + "&overlay", f"--name={self.c.name}"]
            try:                                        # the bar sits against the system tray, in the taskbar's free space
                import win32gui
                tray = win32gui.FindWindowEx(win32gui.FindWindow("Shell_TrayWnd", None), 0, "TrayNotifyWnd", None)
                if tray:
                    args.append(f"--bar-right={win32gui.GetWindowRect(tray)[0]}")
            except Exception:
                pass
            self.window = subprocess.Popen(args, env=env)  # (ELECTRON_RUN_AS_NODE removed: it turns Electron into plain Node)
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
        if sys.platform == "win32":
            threading.Thread(target=self.focus_watch, daemon=True, name="focus").start()
        hour = dt.datetime.now().hour
        part = "morning" if 4 <= hour < 12 else "afternoon" if 12 <= hour < 17 else "evening"
        self.mode = "wake"
        self.set_state("idle")
        if self.use_voice:
            self.say(personality.pick("greet", personality.GREETING[part]))
            self.finish_speaking()
            self.set_state("idle")

    def run(self) -> None:
        if self.use_ui:
            from .ui.server import UIServer
            self.server = UIServer(self.bus, self.on_client, self.c.ui_port, hello=self.hello,
                                   avatar=self.c.data_dir / "avatar.glb")
            self.server.start()
            time.sleep(0.4)
            self.open_window()
            print(_ink("Hologram: ", "2") + self.server.url)
        print(_ink(f"{self.c.name} is starting...", "36"))
        self.boot()
        hint = f'Say "{self.c.name}" and speak' if self.use_voice else "Type to her"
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
                self.agent.handle(text, on_sentence=lambda s: print(_ink(f"{self.c.name:<8}", "36;1") + s, flush=True))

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
        print(_ink(f"{self.c.name} offline.", "36"))

    def _close_window(self) -> None:
        """Close the window's browser, every process of it, not just the launcher."""
        import psutil
        try:
            for p in psutil.Process(self.window.pid).children(recursive=True) + [psutil.Process(self.window.pid)]:
                p.terminate()
        except psutil.Error:
            pass
        profile = str(self.c.data_dir / "window").lower()
        for p in psutil.process_iter(["name", "cmdline"]):
            try:
                if "msedge" in (p.info["name"] or "").lower() and profile in " ".join(p.info["cmdline"] or []).lower():
                    p.terminate()
            except psutil.Error:
                pass
