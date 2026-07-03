#!/usr/bin/env python3
"""Jarvis — a local "hey Jarvis" voice assistant.

Pipeline: openWakeWord (wake word) -> record until silence -> faster-whisper (STT)
-> Ollama local LLM (brain, primed with CLAUDE.md + TASKS.md) -> macOS `say` (TTS).

Built by Jamie Pham as a portfolio project. 100% local, free, private.
"""

import queue
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import requests
import sounddevice as sd

# ---------- config ----------
JARVIS_DIR = Path(__file__).resolve().parent.parent  # the jarvis folder
TASKS_FILE = JARVIS_DIR / "TASKS.md"
MEMORY_FILE = JARVIS_DIR / "CLAUDE.md"

SAMPLE_RATE = 16000
CHUNK = 1280  # 80 ms, what openWakeWord expects
WAKE_THRESHOLD = 0.5
SILENCE_RMS = 350        # below this counts as silence
SILENCE_SECONDS = 1.2    # stop recording after this much silence
MAX_COMMAND_SECONDS = 12
IDLE_RESET_SECONDS = 120  # forget conversation after 2 min quiet

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "llama3.2:3b"

audio_q: "queue.Queue[np.ndarray]" = queue.Queue()


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def audio_callback(indata, frames, t, status):
    audio_q.put(indata[:, 0].copy())


def chime():
    subprocess.Popen(["afplay", "/System/Library/Sounds/Pop.aiff"])


def speak(text: str):
    text = re.sub(r"[*_#`]", "", text).strip()
    if text:
        subprocess.run(["say", text])


def read_file(path: Path) -> str:
    try:
        return path.read_text()
    except OSError:
        return ""


def system_prompt() -> str:
    return (
        "You are Jarvis, Jamie Pham's voice assistant. Jamie is a 1st-year computer "
        "science student at Monash University. Answers are SPOKEN aloud, so reply in "
        "plain conversational sentences, no markdown, under 60 words unless asked for "
        "more. Be direct and helpful.\n\n"
        f"Jamie's memory file:\n{read_file(MEMORY_FILE)}\n\n"
        f"Jamie's current task list:\n{read_file(TASKS_FILE)}\n\n"
        f"Right now it is {datetime.now():%A %d %B %Y, %I:%M %p}."
    )


def ask_llm(history: list) -> str:
    messages = [{"role": "system", "content": system_prompt()}] + history
    try:
        r = requests.post(
            OLLAMA_URL,
            json={"model": OLLAMA_MODEL, "messages": messages, "stream": False},
            timeout=60,
        )
        r.raise_for_status()
        return r.json()["message"]["content"].strip()
    except requests.ConnectionError:
        return "I can't reach my brain. Make sure Ollama is running."
    except Exception as e:  # noqa: BLE001
        return f"Something went wrong: {e}"


def add_task(text: str) -> str:
    """Handle 'add task ...' directly so it actually lands in TASKS.md."""
    task = re.sub(r"^(add (a )?task( to)?|remind me to)\s*", "", text, flags=re.I).strip(" .")
    if not task:
        return "What should the task say?"
    content = read_file(TASKS_FILE)
    if "## Active" in content:
        content = content.replace("## Active", f"## Active\n\n- [ ] **{task.capitalize()}**", 1)
        content = re.sub(r"\n{3,}", "\n\n", content)
        TASKS_FILE.write_text(content)
        return f"Added: {task}."
    return "I couldn't find the Active section in your task list."


def record_command() -> np.ndarray:
    """Record until ~1.2 s of silence (or 12 s max)."""
    chunks, silent, spoke = [], 0.0, False
    start = time.time()
    while time.time() - start < MAX_COMMAND_SECONDS:
        chunk = audio_q.get()
        chunks.append(chunk)
        rms = float(np.sqrt(np.mean(chunk.astype(np.float64) ** 2)))
        if rms > SILENCE_RMS:
            spoke, silent = True, 0.0
        elif spoke:
            silent += len(chunk) / SAMPLE_RATE
            if silent >= SILENCE_SECONDS:
                break
    return np.concatenate(chunks) if chunks else np.array([], dtype=np.int16)


def main():
    log("Loading models (first run downloads them, be patient)...")
    import openwakeword
    from openwakeword.model import Model
    try:
        openwakeword.utils.download_models()
    except Exception:
        pass
    oww = Model(wakeword_models=["hey_jarvis_v0.1"], inference_framework="onnx")

    from faster_whisper import WhisperModel
    whisper = WhisperModel("base.en", compute_type="int8")

    log("Listening for 'hey Jarvis'...")
    history: list = []
    last_used = 0.0

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                        blocksize=CHUNK, callback=audio_callback):
        while True:
            chunk = audio_q.get()
            scores = oww.predict(chunk)
            if max(scores.values()) < WAKE_THRESHOLD:
                continue

            log("Wake word detected.")
            oww.reset()
            chime()
            while not audio_q.empty():  # drop stale audio
                audio_q.get_nowait()

            audio = record_command()
            if audio.size < SAMPLE_RATE // 2:
                continue

            segments, _ = whisper.transcribe(audio.astype(np.float32) / 32768.0,
                                             language="en")
            text = " ".join(s.text for s in segments).strip()
            if not text:
                speak("I didn't catch that.")
                continue
            log(f"Heard: {text}")

            if time.time() - last_used > IDLE_RESET_SECONDS:
                history = []
            last_used = time.time()

            if re.match(r"^(add (a )?task|remind me to)\b", text, flags=re.I):
                reply = add_task(text)
            else:
                history.append({"role": "user", "content": text})
                reply = ask_llm(history)
                history.append({"role": "assistant", "content": reply})
                history = history[-10:]

            log(f"Jarvis: {reply}")
            speak(reply)
            while not audio_q.empty():  # don't hear our own voice
                audio_q.get_nowait()
            oww.reset()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
