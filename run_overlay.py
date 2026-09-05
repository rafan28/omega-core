"""
Jarvis Core — Overlay Entry Point.

Starts the Ctrl+Space hotkey overlay UI.
Requires the FastAPI server to be running on localhost:8000.
"""

import sys
import os

# Ensure project root is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from jarvis.overlay import start_overlay

if __name__ == "__main__":
    print("[Jarvis] Starting overlay...")
    print("[Jarvis] Make sure run_api.py is running on localhost:8000")
    print("[Jarvis] Press Ctrl+Space to toggle the overlay.\n")
    start_overlay()
