"""
Ollama & Local AI availability checker for Omega Core.

Detects:
  1. Whether Ollama is installed on the machine.
  2. Whether the Ollama daemon is running on localhost:11434.
  3. Whether the configured model (e.g. llama3.2) is pulled locally.

Provides clear, actionable instructions when any component is missing,
keeping Omega strictly local-first without external AI uploads.
"""

import os
import shutil
from typing import Dict, Any, List
import requests

from jarvis.config import get as get_config


def is_ollama_installed() -> bool:
    """Check if the Ollama executable exists in PATH or standard Windows install locations."""
    if shutil.which("ollama"):
        return True
    if os.name == "nt":
        candidates = [
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
            os.path.expandvars(r"%ProgramFiles%\Ollama\ollama.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Ollama\ollama.exe"),
        ]
        return any(os.path.exists(p) for p in candidates)
    return False


def _model_matches(target: str, available: List[str]) -> bool:
    t = target.strip().lower()
    if not t:
        return False
    for name in available:
        n = name.strip().lower()
        if n == t:
            return True
        if ":" not in t and n == f"{t}:latest":
            return True
        if ":" not in t and n.startswith(f"{t}:"):
            return True
    return False


def check_ollama_status(timeout: float = 1.0) -> Dict[str, Any]:
    """Inspect local Ollama installation, service reachability, and configured model."""
    model = str(get_config("model", "llama3.2") or "llama3.2").strip()
    installed = is_ollama_installed()
    running = False
    available_models: List[str] = []

    try:
        resp = requests.get("http://127.0.0.1:11434/api/tags", timeout=timeout)
        if resp.status_code == 200:
            running = True
            installed = True
            data = resp.json()
            for item in data.get("models", []) or []:
                m_name = item.get("name") or item.get("model")
                if m_name:
                    available_models.append(str(m_name))
    except Exception:
        running = False

    model_available = running and _model_matches(model, available_models)

    if not installed and not running:
        status = "not_installed"
        message = "Ollama is not installed."
        instructions = (
            f"1. Download Ollama from https://ollama.com/download/windows\n"
            f"2. Install and launch Ollama\n"
            f"3. Run: ollama pull {model}"
        )
    elif not running:
        status = "not_running"
        message = "Ollama is installed, but its local service is not running."
        instructions = (
            f"Launch Ollama from the Start Menu (or run 'ollama serve'), "
            f"then ensure '{model}' is installed via: ollama pull {model}"
        )
    elif not model_available:
        status = "model_missing"
        message = f"Ollama is running, but the '{model}' model is not downloaded."
        instructions = f"Open PowerShell or Command Prompt and run: ollama pull {model}"
    else:
        status = "ready"
        message = f"Local AI ready ({model})"
        instructions = ""

    return {
        "status": status,
        "installed": installed,
        "running": running,
        "model": model,
        "model_available": model_available,
        "available_models": available_models,
        "message": message,
        "instructions": instructions,
    }


def format_ollama_error(exc: Exception, model_override: str = "") -> str:
    """Turn raw Ollama connection/model exceptions into actionable local setup guidance."""
    st = check_ollama_status(timeout=0.8)
    target_model = model_override or st["model"]
    if st["status"] == "not_installed":
        return (
            f"Ollama is not installed. Local AI requires Ollama to run '{target_model}' privately on your PC.\n"
            f"Install from https://ollama.com/download/windows and run: ollama pull {target_model}"
        )
    if st["status"] == "not_running":
        return (
            f"Ollama is not running. Start Ollama from the Start Menu (or run 'ollama serve') "
            f"to use '{target_model}'."
        )
    if st["status"] == "model_missing" or "not found" in str(exc).lower():
        return (
            f"Local AI model '{target_model}' is not downloaded in Ollama.\n"
            f"Run in PowerShell: ollama pull {target_model}"
        )
    err_str = str(exc).lower()
    if "timed out" in err_str or "timeout" in err_str:
        return (
            f"Local AI model '{target_model}' timed out before completing the response. "
            "Try closing heavy apps or retrying the analysis."
        )
    return f"Local AI ({target_model}) error: {exc}"
