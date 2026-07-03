#!/bin/bash
# One-time setup for the Jarvis voice assistant.
set -e
cd "$(dirname "$0")"

echo "==> 1/4 Creating Python environment..."
python3 -m venv .venv
./.venv/bin/pip install --quiet --upgrade pip
./.venv/bin/pip install --quiet -r requirements.txt

echo "==> 2/4 Checking Ollama (the local AI brain)..."
if ! command -v ollama >/dev/null 2>&1; then
  echo ""
  echo "  Ollama isn't installed. Download it from: https://ollama.com/download"
  echo "  Install it, open it once, then re-run this script."
  exit 1
fi

echo "==> 3/4 Downloading the AI model (~2 GB, one time)..."
ollama pull llama3.2:3b

echo "==> 4/4 Done!"
echo ""
echo "  Test it:            ./run.sh        (say 'hey Jarvis' and ask something)"
echo "  Start on login:     ./install_autostart.sh"
echo ""
echo "  NOTE: macOS will ask for microphone permission on first run - click Allow."
