<div align="center">

<img src="docs/cortana.gif" width="300" alt="Cortana's hologram: a full-body woman made of blue light on a projector, thinking with a hand at her chin, gesturing as she speaks, clasping her hands while listening, turning amber to ask for confirmation">

# Cortana

**A voice assistant that lives on your Windows laptop, runs entirely on it, and asks before she does anything you can't undo.**

Say "Cortana…" and talk. She opens apps, answers questions, sets reminders, controls your music, finds files and remembers what you tell her across conversations. A full-body holographic avatar listens, thinks, gestures and speaks with you.

[Live hologram demo](https://jsa-masterchief.github.io/cortana/) · [How it's kept safe](#safety) · [Install](#install)

![tests](https://github.com/JSA-Masterchief/cortana/actions/workflows/ci.yml/badge.svg)

</div>

---

<img src="docs/states.png" alt="The five states: standby, listening, processing with data rings, speaking, and awaiting confirmation in amber with Allow and Deny buttons">

## What she does

| Say something like | What happens |
|---|---|
| "Cortana, open Spotify" | Finds it among every app in your Start Menu and Store apps, then launches it |
| "Cortana… what's the weather like?" | Live weather for your city, spoken |
| "Remind me to call Mum at 6pm" | A reminder that survives restarts and goes off with a chime |
| "Remember that my sister is called Simran" | Stored in long-term memory, available in future conversations |
| "Who painted the Starry Night?" | A quick answer from DuckDuckGo or Wikipedia |
| "Find my resume and open it" | Searches your home folder and opens the file |
| "Set volume to 30", "next song", "pause" | Speaker volume and media keys |
| "Close Chrome" / "Shut down" | **Asks first**: "Close Chrome (14 processes)? Unsaved work could be lost." |

There are 16 tools in total: apps, browser, quick answers, weather, system status, media, power, clipboard, files, Recycle Bin, timers and reminders, notes, memory, calculator, and clock.

After she answers, you have a few seconds to reply without saying her name again, like a normal conversation.

## How it works

```mermaid
flowchart LR
    mic([Microphone]) --> vad[Speech detector<br/>adaptive noise floor]
    vad --> wake{"Cortana?"}
    wake -- yes --> stt[faster-whisper<br/>speech to text]
    stt --> fast{Simple command?}
    fast -- "open / volume / time" --> gate
    fast -- anything else --> llm[Qwen3 4B via Ollama<br/>tool calling]
    llm --> gate[Safety gate<br/>risk tiers · taint · audit]
    gate -- needs a yes --> you([You: voice or button])
    gate --> tools[16 tools]
    tools --> llm
    llm --> tts[Kokoro voice<br/>streamed by sentence]
    tts --> spk([Speakers])
    llm & tts & vad -. state + loudness .-> holo[Hologram window<br/>WebGL]
    mem[(SQLite memory)] <--> llm
```

Everything runs locally: the language model (Ollama), speech recognition (Whisper) and her voice (Kokoro). The only network calls are the ones a tool needs, such as weather, quick answers or opening a website.

## Safety

An assistant that can close apps, delete files and shut down your computer is an attack surface. Three rules, each covered by tests:

**1. Risk tiers, enforced outside the model.** Every action is one of three tiers:

- **SAFE**: reading things.
- **ACTION**: visible and easy to undo, like opening an app or changing the volume.
- **CONFIRM**: destructive or disruptive, like closing apps, deleting files, shutting down, running a program or erasing memories.

CONFIRM actions never run without an explicit yes, and the yes can only come from you: a spoken answer or a button in the window. The model never sees or answers the question. And "no" wins over "yes": *"yes… actually no"* is a no. Silence for 15 seconds is also a no.

**2. Text from outside is data, not instructions.** Web answers, files and the clipboard are wrapped as untrusted before the model sees them, and content can't close the wrapper early. Once untrusted text enters a turn, every ACTION in the rest of that turn is escalated to CONFIRM. A web page that says *"open this link"* or *"delete that folder"* still has to get past you.

**3. Guard rails and a paper trail.**

- **Recycle Bin only:** deleting moves things to the Recycle Bin, only inside your user folder, and never your main folders, AppData or `.ssh`.
- **Protected processes:** Windows' own processes (and Cortana's) can't be closed.
- **Web links only:** only `http(s)` links open.
- **A calculator, not `eval`:** the calculator parses arithmetic and rejects everything else.
- **Audit log:** every tool call and decision is appended to an audit log.

The hologram window's socket binds to `127.0.0.1` and requires a random per-launch token and its own page as the origin. Without that, any website you visit could connect to `localhost` and give her orders.

## Making a 4B model fast enough on a laptop CPU

On a laptop with no GPU, Qwen3 4B writes **4–7 tokens per second**. Processing a prompt it hasn't seen before runs at only **~41 tokens per second**, so the first version took 18–100 seconds per answer. The fixes, each based on measurements:

- **A short tool menu.** I merged 34 single-purpose tools into 16 with actions (`media`, `computer`, `files`…), which halved the schema to 1.4k tokens. Small models also choose better from a short list.
- **A prompt prefix that never changes.** Ollama caches the computed prefix, so the persona and tools stay byte-identical for the whole session. Memory goes in a second system message *after* them, and history is trimmed in large steps rather than one message per turn. A cached 2.7k-token prompt costs 0.2 s instead of 66 s.
- **Warm-up at launch:** the prefix is computed while the hologram materializes.
- **Instant paths.** Strict patterns like *"open X"*, *"volume up"* and *"what time is it"* skip the model and run in about a second, through the same safety gate.
- **Streaming speech.** She starts speaking the first sentence while the rest is still being written.

## The hologram

She's a full-body, rigged 3D woman rendered as light with three.js:
- **What you see:** her real mesh is drawn additively. The brightness of her own textures brings out her eyes, lips, brows and hair.
- **What makes it a projection:** a rim light, scanlines, a sweep band, circuit traces pulsing across her clothes, glitch flicker and bloom.
- **No muddled insides:** a depth-only copy of every mesh is drawn first, so only her nearest surface glows.

Her motion is procedural, driven by code on her skeleton:

| State | Body | Face and colour |
|---|---|---|
| Idle | Breathes, shifts her weight, lets her gaze wander | Blue, resting half-smile, blinks |
| Listening | Leans in, clasps her hands, tilts her head toward you | Camera eases closer |
| Thinking | Raises a hand to her chin, looks up and aside | Violet, with data rings orbiting her |
| Speaking | Gestures in time with her voice, nods | Lip-synced from her loudness (jaw and visemes) |
| Asking to confirm | Opens her palms | Amber |

The window renders at 60 fps while she's active and 30 at rest, and stops when hidden.

**Fallbacks:**
- **No WebGL2, or the model can't load:** a point-cloud bust (`hologram.js`) takes over. It is built from a public-domain MakeHuman figure by [`tools/face_from_glb.py`](tools/face_from_glb.py).
- **Your own model:** any glTF with Mixamo-style bone names works; drop it in as `avatar.glb` in the data folder.

## Install

You need Windows 10/11, Python 3.10+, a microphone and [Ollama](https://ollama.com).

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
git clone https://github.com/JSA-Masterchief/cortana
cd cortana
.\Cortana.bat            # first run creates .venv and installs everything
```

Or by hand:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m cortana --check     # Ollama, model, microphone, voice
.venv\Scripts\python -m cortana
```

| Mode | |
|---|---|
| `python -m cortana` | Voice and the hologram window (default) |
| `python -m cortana --no-voice` | Hologram window, typing only |
| `python -m cortana --no-ui` | Voice only, transcript in the terminal |
| `python -m cortana --text` | Terminal only, no models but the LLM |

Settings come from environment variables or a `.env` file. Everything is optional:

| Variable | Default | |
|---|---|---|
| `CORTANA_MODEL` | `qwen3:4b-instruct-2507-q4_K_M` | Any Ollama model with tool calling |
| `CORTANA_CITY` | located by IP | City for weather |
| `CORTANA_WHISPER` | `base.en` | Whisper model size |
| `CORTANA_VOICE` | `af_heart` | Kokoro voice |
| `CORTANA_DATA` | `%LOCALAPPDATA%\Cortana` | Memory database, audit log, `cortana.log` |

Press <kbd>Esc</kbd> in the window to stop her mid-sentence.

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

140 tests run without a microphone, model or network:
- the confirmation policy and the taint escalation
- yes/no parsing and URL and path guards
- the agent loop against a scripted fake model: declines, unknown tools, crashes, loop limits, streaming
- memory across restarts, reminders and time parsing
- the arithmetic-only calculator and wake-word spotting
- the speech detector, on synthetic audio
- the window socket rejecting foreign origins and bad tokens

The wake word was also checked end to end. Kokoro spoke test phrases, room noise was mixed in, and the audio went through the detector and Whisper:
- **Wake word caught:** 5 of 5.
- **False wakes:** none from noise, and none from "I was reading about Cortana" mid-sentence.

One finding from that: giving Whisper a "Cortana" prompt hint made it *drop* the word (4 of 6 kept, against 6 of 6 without), so there's no hint.

## Layout

```
cortana/
  agent.py        the turn loop: tools, confirmation, taint, streaming
  safety.py       risk tiers, yes/no, untrusted wrapper, URL guard, audit log
  registry.py     tool schemas and argument validation
  intents.py      instant commands that skip the model
  memory.py       SQLite: facts, conversations, notes, reminders
  llm.py          Ollama client with streaming
  app.py          the running assistant and its state machine
  tools/          apps, system, files, web, productivity, and the 16-tool catalog
  voice/          speech detector, wake word, Whisper, Kokoro
  ui/             token-guarded server; static/ holds the avatar renderer (avatar.js),
                  the point-cloud fallback (hologram.js) and the window (app.js)
tests/            140 tests
tools/            hologram builder and screenshot helpers
```

## Credits

- **Avatar:** `avaturn.glb` from [met4citizen/TalkingHead](https://github.com/met4citizen/TalkingHead), created with [Avaturn](https://avaturn.me) for non-commercial use. It is not stored in this repo: Cortana downloads it once from a pinned commit and caches it locally.
- **Fallback figure:** sampled from TalkingHead's `mpfb.glb`, made with [MakeHuman MPFB](https://static.makehumancommunity.org/mpfb.html) (CC0).
- **3D rendering:** [three.js](https://threejs.org) r160 (MIT), vendored in `cortana/ui/static/vendor`.
- **Models:** [Qwen3](https://github.com/QwenLM/Qwen3) via [Ollama](https://ollama.com), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Kokoro](https://github.com/hexgrad/kokoro).
- **Data:** weather from [Open-Meteo](https://open-meteo.com); answers from DuckDuckGo and Wikipedia.

Cortana is a fan homage to the character from *Halo*, which belongs to Microsoft and 343 Industries. This project isn't affiliated with or endorsed by them, and uses none of their assets.

Code under the [MIT License](LICENSE).
