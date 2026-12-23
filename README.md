<div align="center">

<img src="docs/nyx.gif" width="300" alt="Nyx, an anime-style 3D character with long brown hair in a black tactical outfit, standing in a soft blue projection cone, cycling through standby, listening, thinking, speaking and confirmation">

# Nyx

**A voice assistant that lives on your Windows desktop, does real things on your PC, and asks before anything you can't undo.**

Type in the bar on your taskbar or just say "Nyx…". She appears in the corner, does the job — plays the song, finds the tab, opens the app, sets the reminder — hands you back the window you were in, and disappears.

[Live demo](https://jsa-masterchief.github.io/nyx-assistant/) · [Safety](#safety) · [Install](#install) · [Bring your own AI](#bring-your-own-ai)

![tests](https://github.com/JSA-Masterchief/nyx-assistant/actions/workflows/ci.yml/badge.svg)

</div>

---

<img src="docs/states.png" alt="Five states side by side: standby, listening, processing, speaking, and awaiting confirmation in amber with Deny and Allow buttons">

## What she does

| Say or type something like | What happens |
|---|---|
| "Play Saadgi by Nusrat" | Finds the top YouTube result and plays it (and closes the last video she opened) |
| "Switch to the tab playing music" | Reads your browser's tabs and jumps to the right one |
| "Open an incognito Brave window" | Launches the app with the right command-line options |
| "Type hello in Notepad" | Switches to (or opens) Notepad and types it |
| "Remind me to call Mum at 6pm" | A reminder that survives restarts and goes off with a chime |
| "What's the news on cricket?" | The top headlines, read out in one breath |
| "How many tabs do I have open?" | "You've got 12 tabs open, including…" (and maybe a gentle remark) |
| "Draft a WhatsApp to Aman saying I'm running late" | Opens the draft for you to send; she never sends it herself |
| "Dark mode" · "volume 30" · "next song" | Done instantly, no AI round-trip |
| "Close Chrome" · "Shut down" | **Asks first**: "Close Chrome (14 processes)? Unsaved work could be lost." |

**24 tools**: apps, windows, browser tabs, YouTube playback, typing and shortcuts, Windows settings, message drafts, news, weather, quick answers, files and downloads, Recycle Bin, timers and reminders, notes, long-term memory, clipboard, media and volume, power, a calculator, the clock, and — for anything else Windows can do — a PowerShell command that she shows you and you approve.

## On your desktop

- **A bar on your taskbar.** A slim text field and mic sit in the taskbar's empty space, next to the system tray. They stay put over other apps and hide when something goes fullscreen.
- **Invisible until needed.** Ask and she fades in, small, in the corner. Her window is click-through except where she actually is.
- **Hands your window back.** If she only answered a question, focus returns to whatever you were doing. If she opened something for you, she leaves you there.
- **Conversational.** After a spoken request you have a few seconds to follow up without her name. Throwaway words ("okay", "thanks") in that window are ignored, so talking to someone else doesn't trigger her.

## Her personality

Nyx is dry, quick, a little teasing and fiercely loyal: a capable partner, never a help desk. She calls you "Chief" by default. Short, predictable moments (opening an app, a timer, a greeting) draw from banks of hand-written lines and never repeat back to back; everything else comes from the model, guided by the same voice. Greetings and thanks are answered instantly without the model at all.

Her body speaks too: a library of procedural gestures (a wave, a shrug, a nod, a hand to the temple, presenting an answer…), chosen from what she's saying and blended with facial expressions, plus hair and cloth physics.

### Her voice

Stock text-to-speech sounds flat because it reads every clause the same way. Her voice ([Kokoro](https://github.com/hexgrad/kokoro), a blend of two stock voices) is rendered clause by clause:

- **Real pauses** sized to the punctuation (a comma, a full stop, a question, an ellipsis), with soft fades — never a hard cut.
- **Pitch contours** per clause: a lift on questions, a settle at the end of a statement, a lean forward when the sentence continues. Kept in a narrow band so she never sounds squeaky or thick.
- **Emphasis** on the words that carry the meaning, and short words like "Chief" kept with their neighbours so they aren't spoken in isolation.
- **Pronunciation fixes** for brand names (WhatsApp, YouTube…), and a light shimmer and room tone for an AI-in-the-machine quality.

## How it works

```mermaid
flowchart LR
    bar([Taskbar bar]) --> fast
    mic([Microphone]) --> vad[Speech detector<br/>adaptive noise floor]
    vad --> wake{"Her name?"}
    wake -- yes --> stt[faster-whisper<br/>speech to text]
    stt --> fast{Instant command<br/>or small talk?}
    fast -- "play / volume / tabs / time" --> gate
    fast -- anything else --> llm[Model with tool calling<br/>local Ollama or a cloud API]
    llm --> gate[Safety gate<br/>risk tiers · taint · audit]
    gate -- needs a yes --> you([You: voice or button])
    gate --> tools[24 tools]
    tools --> llm
    llm --> tts[Kokoro voice<br/>clause-by-clause delivery]
    tts --> spk([Speakers])
    llm & tts & vad -. state + loudness .-> avatar[Desktop overlay<br/>three.js + VRM]
    mem[(SQLite memory)] <--> llm
```

By default everything runs on your PC: the language model ([Ollama](https://ollama.com)), speech recognition (Whisper) and her voice (Kokoro). The only network calls are the ones a tool needs, such as the news, the weather or YouTube — unless you choose a cloud model.

## Bring your own AI

The default brain is Qwen3 4B, local and private but slow on a laptop CPU, and it sometimes picks the wrong tool. Point her at any model you like in `.env` (copy [`.env.example`](.env.example)):

| Provider | Settings |
|---|---|
| Local Ollama (default) | `NYX_MODEL=` any Ollama model with tool calling |
| Claude | `NYX_PROVIDER=anthropic`, `NYX_API_KEY=…` (defaults to Claude Haiku; set `NYX_MODEL` for another) |
| OpenAI | `NYX_PROVIDER=openai`, `NYX_API_KEY=…`, `NYX_MODEL=…` |
| Groq, OpenRouter, Gemini, LM Studio, vLLM… | as OpenAI, plus `NYX_BASE_URL=` the provider's OpenAI-compatible endpoint |

The safety gate, confirmations, instant commands, personality and voice are the same whichever model you use. Her history is stored in one format and translated at the edge, and with Claude the fixed persona and tool list are prompt-cached. With a cloud model, what you say to her is sent to that provider.

## Safety

An assistant that can close apps, delete files, type into windows and run commands is an attack surface. Three rules, each covered by tests:

**1. Risk tiers, enforced outside the model.** Every action is one of three tiers:

- **SAFE**: reading things.
- **ACTION**: visible and easy to undo, like opening an app or changing the volume.
- **CONFIRM**: destructive or disruptive: closing apps, deleting files, shutting down, erasing memories, typing into a terminal, and every PowerShell command.

The tier can depend on the arguments: typing into Notepad is an ACTION, typing into a terminal is CONFIRM. CONFIRM actions never run without an explicit yes, and the yes can only come from you: a spoken answer or a button. The model never sees or answers the question. "No" wins over "yes" (*"yes… actually no"* is a no), and 15 seconds of silence is a no.

**2. Text from outside is data, not instructions.** Web answers, page and window titles, files and the clipboard are wrapped as untrusted before the model sees them, and content can't close the wrapper early. Once untrusted text enters a turn, every ACTION for the rest of that turn is escalated to CONFIRM. A web page that says *"open this link"* or *"delete that folder"* still has to get past you.

**3. Guard rails and a paper trail.**

- **Recycle Bin only:** deleting moves things to the Recycle Bin, only inside your user folder, and never your main folders, AppData or `.ssh`.
- **Protected processes:** Windows' own processes (and hers) can't be closed.
- **Drafts, not sends:** emails and WhatsApp messages are opened as drafts for you to send.
- **Web links only:** only `http(s)` links open.
- **A calculator, not `eval`:** arithmetic is parsed; everything else is rejected.
- **Audit log:** every tool call and decision is appended to an audit log.

The overlay's socket binds to `127.0.0.1` and requires a random per-launch token and its own page as the origin. Without that, any website you visit could connect to `localhost` and give her orders.

## Making a 4B model usable on a laptop CPU

On a laptop with no GPU, Qwen3 4B writes **2–7 tokens per second** and reads an uncached prompt at **~41 tokens per second**, so the first version took 18–100 seconds per answer. The fixes, each based on measurements:

- **Instant paths first.** Strict patterns cover the everyday commands — play, switch tab, volume, reminders, news, dark mode, "how many tabs", small talk — and run in about a second, through the same safety gate.
- **One model pass, not two.** Actions that report themselves ("Opened Spotify.", "Playing…") are answered from the result in her voice instead of a second trip through the model.
- **A prompt prefix that never changes.** Ollama caches the computed prefix, so the persona and tools stay byte-identical all session; memory goes in a second system message after them, and tool results kept in history are capped. A cached prompt costs 0.2 s instead of over a minute.
- **A grouped tool menu.** Related functions share one tool with an `action`, which keeps the schema small and helps a small model choose.
- **Warm-up at launch** and a short "One sec, Chief" only when a tool is genuinely taking a while.
- **Catching a small model's mistakes.** If it claims it can't do something it has a tool for, or claims it did something without calling a tool, the answer is replaced before it is spoken.

## The avatar

Nyx is a VRoid Studio character (VRM 1.0) rendered with three.js and [three-vrm](https://github.com/pixiv/three-vrm), in her own anime (MToon) materials over a transparent window. Spring-bone physics move her hair and clothes. Her motion is procedural, driven by code on her skeleton:

| State | What she does |
|---|---|
| Idle | Breathes, shifts her weight, lets her gaze wander, glances up now and then |
| Listening | Leans in and nods; if you talk a while, tucks her hair back |
| Thinking | Crosses her arms, puts a hand to her temple or looks up and aside |
| Speaking | Lip-synced to her voice, with gestures picked from what she's saying |
| Asking to confirm | Opens her palms |

Her face follows her words too: joy, amusement, sympathy, surprise or warmth, blended over blinking and lip-sync. She waves when she first appears (at most once every ten minutes; otherwise a nod).

**Use your own character:** save any VRM (or glTF with a humanoid rig) as `avatar.glb` in the data folder. On the web demo, `?holo` renders any figure as a hologram of light instead.

**Fallback:** with no WebGL2, a point-cloud bust (`hologram.js`) takes over.

## Install

You need Windows 10/11, Python 3.10+ and a microphone. For the default local brain, install [Ollama](https://ollama.com). For the desktop overlay, [Node.js](https://nodejs.org) (without it she opens in an Edge app window instead).

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
git clone https://github.com/JSA-Masterchief/nyx-assistant
cd nyx-assistant
cd desktop; npm install; cd ..     # the overlay and taskbar bar (Electron)
.\Nyx.bat                          # first run creates .venv and installs everything
```

Or by hand:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m nyx --check     # model, microphone, voice
.venv\Scripts\python -m nyx
```

| Mode | |
|---|---|
| `python -m nyx` | Voice, the taskbar bar and the overlay (default) |
| `python -m nyx --no-voice` | Typing only |
| `python -m nyx --no-ui` | Voice only, transcript in the terminal |
| `python -m nyx --text` | Terminal only |

Settings come from environment variables or a `.env` file; everything is optional. See [`.env.example`](.env.example) for the full list.

| Variable | Default | |
|---|---|---|
| `NYX_NAME` | `Nyx` | Her name, and her wake word |
| `NYX_TITLE` | `Chief` | What she calls you |
| `NYX_PRONOUN` | `they` | How her instructions refer to you: `he`, `she` or `they` |
| `NYX_PROVIDER` | `ollama` | `ollama`, `anthropic` or `openai` (any OpenAI-compatible API) |
| `NYX_MODEL` | `qwen3:4b-instruct-2507-q4_K_M` | The model |
| `NYX_CITY` | located by IP | City for the weather |
| `NYX_VOICE` | `af_heart:0.6+af_kore:0.4\|fx` | Kokoro voice blend, `\|fx` for the shimmer |
| `NYX_RETURN` | `smart` | Give your window back: `smart`, `always` or `never` |
| `NYX_DATA` | `%LOCALAPPDATA%\Nyx` | Memory, audit log, `nyx.log` |

Press <kbd>Esc</kbd> to stop her mid-sentence, or just say "stop".

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

198 tests run without a microphone, model or network:
- the confirmation policy, argument-dependent risk and taint escalation
- yes/no parsing and URL and path guards
- the agent loop against a scripted fake model: declines, unknown tools, crashes, loop limits, the fake-refusal and fake-claim catchers, single-pass replies, never speaking an overruled answer
- the instant commands and the small-talk replies
- the cloud clients' message translation for Anthropic and OpenAI
- her line banks, tab and news summaries, and the voice's pitch band
- memory across restarts, reminders and time parsing
- wake-word spotting, including sound-alikes for short names (Nyx, Nix, Nicks…)
- the speech detector, on synthetic audio
- the overlay socket rejecting foreign origins and bad tokens

## Layout

```
nyx/
  agent.py        the turn loop: tools, confirmation, taint, catchers
  personality.py  her line banks and spoken summaries
  intents.py      instant commands that skip the model
  safety.py       risk tiers, yes/no, untrusted wrapper, URL guard, audit log
  registry.py     tool schemas and argument validation
  memory.py       SQLite: facts, conversations, notes, reminders
  llm.py          Ollama, Anthropic and OpenAI-compatible clients
  app.py          the running assistant: ears, worker, focus hand-back
  tools/          apps, desktop (windows, tabs, typing, YouTube), system, files, web,
                  productivity, and the 24-tool catalog
  voice/          speech detector, wake word, Whisper, Kokoro delivery
  ui/             token-guarded server; static/ holds the avatar (avatar.js),
                  the taskbar bar (bar.html) and the window (app.js)
desktop/          Electron: the transparent overlay, the taskbar bar and the tray icon
tests/            198 tests
tools/            screenshot and voice-design helpers
```

## Credits

- **Character:** Nyx was designed by Jujhaar Singh Aidhen in [VRoid Studio](https://vroid.com/en/studio). The model file (`nyx/ui/static/models/nyx.vrm`) is **not** covered by the MIT license: all rights reserved, for viewing in this project only.
- **3D:** [three.js](https://threejs.org) r160 (MIT) and [@pixiv/three-vrm](https://github.com/pixiv/three-vrm) 3.4 (MIT), vendored in `nyx/ui/static/vendor`.
- **Fallback figure:** sampled from a [MakeHuman MPFB](https://static.makehumancommunity.org/mpfb.html) figure (CC0).
- **Models:** [Qwen3](https://github.com/QwenLM/Qwen3) via [Ollama](https://ollama.com), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Kokoro](https://github.com/hexgrad/kokoro).
- **Desktop:** [Electron](https://www.electronjs.org).
- **Data:** weather from [Open-Meteo](https://open-meteo.com); news from Google News RSS; answers from DuckDuckGo and Wikipedia.

Code under the [MIT License](LICENSE).
