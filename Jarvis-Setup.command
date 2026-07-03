#!/bin/bash
# Double-click me: installs everything Jarvis needs, end to end.
set -e
cd "$(dirname "$0")"
echo "=============================================="
echo "  JARVIS FULL SETUP - sit back, this is automatic"
echo "=============================================="

# --- 1. Ollama (local AI brain) ---
if ! command -v ollama >/dev/null 2>&1 && [ ! -d /Applications/Ollama.app ]; then
  echo "==> Installing Ollama..."
  if command -v brew >/dev/null 2>&1; then
    brew install --quiet ollama
  else
    echo "    Downloading Ollama app (~200 MB)..."
    curl -fL -o /tmp/Ollama-darwin.zip https://ollama.com/download/Ollama-darwin.zip
    unzip -q -o /tmp/Ollama-darwin.zip -d /Applications
    rm /tmp/Ollama-darwin.zip
  fi
fi

# --- 2. Start the Ollama server ---
echo "==> Starting Ollama..."
if [ -d /Applications/Ollama.app ]; then
  open -ga Ollama || true
  OLLAMA_BIN="/Applications/Ollama.app/Contents/Resources/ollama"
else
  (nohup ollama serve >/dev/null 2>&1 &) || true
  OLLAMA_BIN="$(command -v ollama)"
fi
for i in $(seq 1 30); do
  curl -s http://localhost:11434 >/dev/null && break
  sleep 2
done
if ! curl -s http://localhost:11434 >/dev/null; then
  echo "!! Ollama isn't responding. Open the Ollama app once, then re-run this file."
  read -n 1 -s -r -p "Press any key to close..."; exit 1
fi

# --- 3. AI model (~2 GB, one time) ---
echo "==> Downloading the AI model (llama3.2:3b, ~2 GB - grab a coffee)..."
"$OLLAMA_BIN" pull llama3.2:3b

# --- 4. Python environment ---
echo "==> Setting up Python environment..."
python3 -m venv .venv
./.venv/bin/pip install --quiet --upgrade pip
./.venv/bin/pip install --quiet -r requirements.txt

# --- 5. Pre-download voice models so first run is instant ---
echo "==> Downloading wake-word + speech models..."
./.venv/bin/python - <<'PY'
import openwakeword.utils
openwakeword.utils.download_models()
from faster_whisper import WhisperModel
WhisperModel("base.en", compute_type="int8")
print("models ready")
PY

# --- 6. Autostart at login + start now ---
echo "==> Installing autostart..."
bash install_autostart.sh

echo ""
echo "=============================================="
echo "  DONE. Jarvis is running and will auto-start at login."
echo "  If macOS asks about MICROPHONE access - click Allow."
echo "  Try saying:  hey Jarvis ... what's on my task list?"
echo "=============================================="
read -n 1 -s -r -p "Press any key to close..."
