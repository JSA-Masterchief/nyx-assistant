import os
import tempfile

import numpy as np
import sounddevice as sd
import soundfile as sf

from faster_whisper import WhisperModel
from kokoro import KPipeline


# -------------------------
# Configuration
# -------------------------

WHISPER_MODEL = "base.en"
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE_TYPE = "int8"

SAMPLE_RATE = 16000
CHANNELS = 1

KOKORO_LANGUAGE = "a"
KOKORO_VOICE = "af_heart"
KOKORO_SPEED = 0.98

MAX_RECORD_SECONDS = 15


# -------------------------
# Models
# -------------------------

print("[Voice] Loading speech recognition model...")

whisper_model = WhisperModel(
    WHISPER_MODEL,
    device=WHISPER_DEVICE,
    compute_type=WHISPER_COMPUTE_TYPE,
)

print("[Voice] Loading text-to-speech model...")

tts_pipeline = KPipeline(
    lang_code=KOKORO_LANGUAGE
)

print("[Voice] Voice systems ready.")


# -------------------------
# Speech Recognition
# -------------------------

def record_audio():

    print()
    print("🎤 Listening...")

    audio = sd.rec(
        int(MAX_RECORD_SECONDS * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="float32",
    )

    sd.wait()

    print("🎤 Recording complete.")

    return audio


def transcribe_audio(audio):

    temp_path = None

    try:

        with tempfile.NamedTemporaryFile(
            suffix=".wav",
            delete=False,
        ) as temp:

            temp_path = temp.name

        sf.write(
            temp_path,
            audio,
            SAMPLE_RATE,
        )

        segments, info = whisper_model.transcribe(
            temp_path,
            beam_size=5,
            language="en",
            vad_filter=True,
        )

        text = " ".join(
            segment.text.strip()
            for segment in segments
        ).strip()

        return text

    finally:

        if temp_path and os.path.exists(temp_path):

            try:
                os.remove(temp_path)
            except OSError:
                pass


def listen():

    audio = record_audio()

    text = transcribe_audio(audio)

    if text:

        print(f"You: {text}")

    else:

        print("🎤 I didn't catch that.")

    return text


# -------------------------
# Text To Speech
# -------------------------

def speak(text):

    if not text:
        return

    text = text.strip()

    if not text:
        return

    print("🔊 Speaking...")

    audio_chunks = []

    generator = tts_pipeline(
        text,
        voice=KOKORO_VOICE,
        speed=KOKORO_SPEED,
        split_pattern=r"\n+",
    )

    for _, _, audio in generator:

        audio_chunks.append(
            np.asarray(audio)
        )

    if not audio_chunks:
        return

    audio = np.concatenate(audio_chunks)

    sd.play(
        audio,
        24000,
    )

    sd.wait()


# -------------------------
# Standalone Test
# -------------------------

if __name__ == "__main__":

    print()
    print("Cortana Voice Test")
    print("------------------")

    speak(
        "Hello. Voice systems are online. "
        "How can I help?"
    )

    while True:

        choice = input(
            "\nPress Enter to test microphone, "
            "or type 'exit': "
        ).strip()

        if choice.lower() == "exit":
            break

        text = listen()

        if text:

            speak(
                f"You said: {text}"
            )