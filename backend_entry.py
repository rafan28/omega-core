"""
Standalone backend entry point for packaged Omega Desktop releases.

Handles:
  - Windowless PyInstaller stdout/stderr logging to %LOCALAPPDATA%\\Omega\\logs
  - Port 8000 single-instance & conflict detection before Uvicorn starts
  - Clean startup of Jarvis Core FastAPI server
"""

import os
import sys
import socket
import urllib.request
import urllib.error


def _setup_headless_stdio():
    """Ensure stdout/stderr are valid file-like objects when running with --noconsole."""
    from jarvis.paths import get_log_dir

    log_dir = get_log_dir()
    log_path = os.path.join(log_dir, "omega_backend.log")
    if sys.stdout is None or sys.stderr is None:
        log_file = open(log_path, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file


def _check_existing_port(host: str = "127.0.0.1", port: int = 8000) -> str:
    """Return 'free', 'omega', or 'conflict' depending on port 8000 state."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        if s.connect_ex((host, port)) != 0:
            return "free"

    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=1.5) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            if resp.status == 200 and ("healthy" in body or "degraded" in body or "components" in body):
                return "omega"
    except Exception:
        pass
    return "conflict"


def main():
    _setup_headless_stdio()

    port_state = _check_existing_port("127.0.0.1", 8000)
    if port_state == "omega":
        print("[BACKEND] Omega backend is already active on 127.0.0.1:8000. Exiting duplicate.")
        sys.exit(0)
    elif port_state == "conflict":
        print("[BACKEND ERROR] Port 8000 is already occupied by another non-Omega application.")
        sys.exit(2)

    from api.main import app
    import uvicorn

    print("[BACKEND] Launching Omega FastAPI service on 127.0.0.1:8000...")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_config=None)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
