#!/bin/bash
# Double-click to restart Jarvis (picks up code changes).
PLIST="$HOME/Library/LaunchAgents/com.jamie.jarvis.plist"
launchctl unload "$PLIST" 2>/dev/null
sleep 1
launchctl load "$PLIST"
echo "Jarvis restarted."
sleep 2
