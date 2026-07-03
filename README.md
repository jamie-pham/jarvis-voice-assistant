# Jarvis voice assistant

A "hey Jarvis" wake-word assistant that runs 100% locally on my Mac. Built as a
portfolio project.

**How it works:** microphone → [openWakeWord](https://github.com/dscripka/openWakeWord)
detects "hey Jarvis" → records until I stop talking → [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
transcribes → a local LLM via [Ollama](https://ollama.com) answers (primed with my
task list and memory files) → macOS text-to-speech speaks the reply.

## Setup

```bash
cd ~/jarvis/voice-assistant
bash setup.sh              # installs everything (needs Ollama installed first)
./run.sh                   # test it — say "hey Jarvis, what's on my task list?"
./install_autostart.sh     # start automatically at login
```

## Things to say

- "Hey Jarvis... what's on my task list?"
- "Hey Jarvis... add task finish algo assignment"
- "Hey Jarvis... explain big O notation in simple terms"

## Notes

- First run downloads the wake-word and speech models (a few hundred MB).
- macOS asks for microphone permission on first run — allow it.
- iPhone can't run custom wake words (Apple restriction); use the Claude app's
  voice mode there instead.

## Ideas / roadmap

- [ ] Interrupt Jarvis while he's speaking
- [ ] Swap `say` for a nicer neural voice (Piper)
- [ ] Read out the 8:30 AM daily briefing
- [ ] Publish on GitHub with a demo video (CV asset!)
