"""python -m nyx [--text | --no-voice | --no-ui] [--check]"""
from __future__ import annotations

import argparse
import sys


def check(config) -> int:
    from .llm import make_llm
    print(f"data folder   {config.data_dir}")
    ok, why = make_llm(config).health()
    print(f"{config.provider:13} {'ok' if ok else why}  ({config.model or 'no model set'})")
    try:
        import sounddevice as sd
        print(f"microphone    {sd.query_devices(kind='input')['name']}")
        print(f"speakers      {sd.query_devices(kind='output')['name']}")
    except Exception as e:
        print(f"audio         unavailable: {e}")
        ok = False
    for mod in ("faster_whisper", "kokoro"):
        try:
            __import__(mod)
            print(f"{mod:13} ok")
        except ImportError:
            print(f"{mod:13} missing (pip install -r requirements.txt)")
            ok = False
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="nyx", description="Nyx, a local voice assistant.")
    ap.add_argument("--text", action="store_true", help="terminal only: type, no voice, no window")
    ap.add_argument("--no-voice", action="store_true", help="hologram window, typing instead of speaking")
    ap.add_argument("--no-ui", action="store_true", help="voice only, no hologram window")
    ap.add_argument("--check", action="store_true", help="check Ollama, the model and audio devices")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from .config import Config
    config = Config.from_env()
    if a.check:
        return check(config)
    from .app import Nyx
    Nyx(config, ui=not (a.text or a.no_ui), voice=not (a.text or a.no_voice)).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
