#!/bin/bash
# Run Jarvis in the foreground (good for testing). Ctrl+C to stop.
cd "$(dirname "$0")"
exec ./.venv/bin/python jarvis.py
