#!/usr/bin/env python3
"""Jarvis — a local "hey Jarvis" voice assistant.

Pipeline: openWakeWord (wake word) -> record until silence -> faster-whisper (STT)
-> Ollama local LLM (brain, primed with CLAUDE.md + TASKS.md) -> Piper neural TTS
(macOS `say` fallback). Streams the reply sentence-by-sentence for low latency,
and keeps listening after replying so conversations flow without the wake word.

Built by Jamie Pham as a portfolio project. 100% local, free, private.
"""

import json
import queue
import re
import subprocess
import sys
import threading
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
FOLLOWUP_SECONDS = 4.0    # keep listening after a reply
FOLLOWUP_QUESTION_SECONDS = 8.0  # ...longer if Jarvis asked a question

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "llama3.2:3b"
OLLAMA_KEEP_ALIVE = "24h"  # keep model loaded -> fast first token

VOICE = "Daniel"  # macOS fallback voice
PIPER_BIN = Path(__file__).resolve().parent / ".venv" / "bin" / "piper"
PIPER_MODEL = Path(__file__).resolve().parent / "voices" / "en_GB-alan-medium.onnx"

audio_q: "queue.Queue[np.ndarray]" = queue.Queue()
speech_q: "queue.Queue[str]" = queue.Queue()


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def audio_callback(indata, frames, t, status):
    audio_q.put(indata[:, 0].copy())


def chime():
    subprocess.Popen(["afplay", "/System/Library/Sounds/Pop.aiff"])


# ---------- speech output (worker thread keeps playback ordered) ----------

def _speak_now(text: str):
    if PIPER_BIN.exists() and PIPER_MODEL.exists():  # neural British voice
        wav = "/tmp/jarvis_tts.wav"
        r = subprocess.run(
            [str(PIPER_BIN), "--model", str(PIPER_MODEL), "--output_file", wav],
            input=text.encode(), capture_output=True,
        )
        if r.returncode == 0:
            subprocess.run(["afplay", wav])
            return
    if subprocess.run(["say", "-v", VOICE, text]).returncode != 0:
        subprocess.run(["say", text])


def speaker_loop():
    while True:
        text = speech_q.get()
        try:
            text = re.sub(r"[*_#`]", "", text).strip()
            if text:
                _speak_now(text)
        finally:
            speech_q.task_done()


def speak(text: str, wait: bool = True):
    speech_q.put(text)
    if wait:
        speech_q.join()


# ---------- memory / brain ----------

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


SENTENCE_RE = re.compile(r"\s*(.+?[.!?])(?=\s|$)", re.S)


def ask_llm(history: list) -> str:
    """Stream the reply from Ollama, speaking each sentence as it completes."""
    messages = [{"role": "system", "content": system_prompt()}] + history
    payload = {"model": OLLAMA_MODEL, "messages": messages,
               "stream": True, "keep_alive": OLLAMA_KEEP_ALIVE}
    buf, full = "", ""
    try:
        with requests.post(OLLAMA_URL, json=payload, stream=True, timeout=120) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                tok = json.loads(line).get("message", {}).get("content", "")
                buf += tok
                full += tok
                while True:
                    m = SENTENCE_RE.match(buf)
                    if not m:
                        break
                    speak(m.group(1), wait=False)  # speak while still generating
                    buf = buf[m.end():]
        if buf.strip():
            speak(buf.strip(), wait=False)
        return full.strip() or "Sorry, I came up blank."
    except requests.ConnectionError:
        msg = "I can't reach my brain. Make sure Ollama is running."
    except Exception as e:  # noqa: BLE001
        msg = f"Something went wrong: {e}"
    speak(msg, wait=False)
    return msg


def warm_up_llm():
    try:
        requests.post(OLLAMA_URL, json={
            "model": OLLAMA_MODEL, "stream": False,
            "keep_alive": OLLAMA_KEEP_ALIVE,
            "messages": [{"role": "user", "content": "hi"}],
        }, timeout=120)
        log("LLM warmed up and pinned in memory.")
    except Exception:
        log("LLM warm-up failed (is Ollama running?).")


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


# ---------- audio input ----------

def chunk_rms(chunk: np.ndarray) -> float:
    return float(np.sqrt(np.mean(chunk.astype(np.float64) ** 2)))


def record_command(seed=None) -> np.ndarray:
    """Record until ~1.2 s of silence (or 12 s max)."""
    chunks = list(seed or [])
    silent, spoke = 0.0, bool(seed)
    start = time.time()
    while time.time() - start < MAX_COMMAND_SECONDS:
        chunk = audio_q.get()
        chunks.append(chunk)
        if chunk_rms(chunk) > SILENCE_RMS:
            spoke, silent = True, 0.0
        elif spoke:
            silent += len(chunk) / SAMPLE_RATE
            if silent >= SILENCE_SECONDS:
                break
    return np.concatenate(chunks) if chunks else np.array([], dtype=np.int16)


def wait_for_followup(timeout: float):
    """After Jarvis speaks, listen for a reply WITHOUT the wake word.
    Returns recorded audio if the user starts talking, else None."""
    start = time.time()
    while time.time() - start < timeout:
        try:
            chunk = audio_q.get(timeout=0.5)
        except queue.Empty:
            continue
        if chunk_rms(chunk) > SILENCE_RMS:
            return record_command(seed=[chunk])
    return None


def drain_audio():
    while not audio_q.empty():
        audio_q.get_nowait()


# ---------- main ----------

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

    threading.Thread(target=speaker_loop, daemon=True).start()
    threading.Thread(target=warm_up_llm, daemon=True).start()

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
            drain_audio()

            audio = record_command()
            # Conversation loop: no wake word needed until the user goes quiet.
            while True:
                if audio is None or audio.size < SAMPLE_RATE // 2:
                    break

                segments, _ = whisper.transcribe(
                    audio.astype(np.float32) / 32768.0, language="en")
                text = " ".join(s.text for s in segments).strip()
                if not text or re.fullmatch(r"(never ?mind|stop|thank(s| you)\.?)",
                                            text, flags=re.I):
                    break
                log(f"Heard: {text}")

                if time.time() - last_used > IDLE_RESET_SECONDS:
                    history = []
                last_used = time.time()

                if re.match(r"^(add (a )?task|remind me to)\b", text, flags=re.I):
                    reply = add_task(text)
                    speak(reply, wait=False)
                else:
                    history.append({"role": "user", "content": text})
                    reply = ask_llm(history)  # speaks while generating
                    history.append({"role": "assistant", "content": reply})
                    history = history[-10:]

                log(f"Jarvis: {reply}")
                speech_q.join()  # wait until playback finishes
                drain_audio()    # don't hear our own voice

                timeout = (FOLLOWUP_QUESTION_SECONDS
                           if reply.rstrip().endswith("?") else FOLLOWUP_SECONDS)
                audio = wait_for_followup(timeout)

            oww.reset()
            drain_audio()
            log("Back to wake-word listening.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
