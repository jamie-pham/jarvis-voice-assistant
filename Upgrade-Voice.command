#!/bin/bash
# Double-click me: installs the Piper neural British voice, tests it, restarts Jarvis.
set -e
cd "$(dirname "$0")"
echo "==> Installing Piper TTS..."
./.venv/bin/pip install --quiet piper-tts

echo "==> Downloading the British voice model (~65 MB)..."
mkdir -p voices
BASE="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/alan/medium"
curl -fL -o voices/en_GB-alan-medium.onnx "$BASE/en_GB-alan-medium.onnx"
curl -fL -o voices/en_GB-alan-medium.onnx.json "$BASE/en_GB-alan-medium.onnx.json"

echo "==> Voice test..."
echo "Good afternoon, sir. All systems are now online." | ./.venv/bin/piper --model voices/en_GB-alan-medium.onnx --output_file /tmp/jarvis_voice_test.wav
afplay /tmp/jarvis_voice_test.wav

echo "==> Restarting Jarvis..."
PLIST="$HOME/Library/LaunchAgents/com.jamie.jarvis.plist"
launchctl unload "$PLIST" 2>/dev/null || true
sleep 1
launchctl load "$PLIST"
echo ""
echo "DONE - Jarvis now speaks with the neural British voice."
read -n 1 -s -r -p "Press any key to close..."
