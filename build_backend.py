"""
Build script to package the Omega FastAPI Python backend into a standalone
directory bundle using PyInstaller (--onedir) and place it inside
src-tauri/resources/backend/ for Tauri NSIS packaging.
"""

import glob
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.join(ROOT, "build_staging")
DIST_DIR = os.path.join(ROOT, "dist_backend")
WORK_DIR = os.path.join(ROOT, "build_pyinstaller")
RESOURCES_DIR = os.path.join(ROOT, "src-tauri", "resources")
BACKEND_DEST = os.path.join(RESOURCES_DIR, "backend")


def stage_local_embedding_model() -> str:
    """Copy local HuggingFace all-MiniLM-L6-v2 snapshot so offline startup works cleanly."""
    model_dest = os.path.join(STAGING, "models", "all-MiniLM-L6-v2")
    if os.path.isdir(model_dest) and os.path.exists(os.path.join(model_dest, "modules.json")):
        return model_dest

    hf_cache = os.path.join(
        os.path.expanduser("~"),
        ".cache",
        "huggingface",
        "hub",
        "models--sentence-transformers--all-MiniLM-L6-v2",
        "snapshots",
    )
    snapshots = glob.glob(os.path.join(hf_cache, "*"))
    if snapshots:
        snap = snapshots[0]
        print(f"[BUILD] Staging local embedding model from {snap}...")
        os.makedirs(os.path.dirname(model_dest), exist_ok=True)
        if os.path.exists(model_dest):
            shutil.rmtree(model_dest)
        shutil.copytree(snap, model_dest)
        return model_dest

    print("[BUILD] Warning: Local SentenceTransformer snapshot not found in HF cache.")
    return ""


def main():
    pyinstaller_py = os.path.join(ROOT, "venv", "Scripts", "python.exe")
    if not os.path.exists(pyinstaller_py):
        pyinstaller_py = sys.executable

    model_dir = stage_local_embedding_model()

    for d in (DIST_DIR, WORK_DIR):
        if os.path.exists(d):
            shutil.rmtree(d)

    cmd = [
        pyinstaller_py,
        "-m", "PyInstaller",
        "--onedir",
        "--noconsole",
        "--noconfirm",
        "--clean",
        "--name", "omega-backend",
        "--distpath", DIST_DIR,
        "--workpath", WORK_DIR,
        "--specpath", ROOT,
        "--add-data", f"{os.path.join(ROOT, 'config.json')};.",
        "--add-data", f"{os.path.join(ROOT, 'api')};api",
        "--add-data", f"{os.path.join(ROOT, 'jarvis')};jarvis",
        "--add-data", f"{os.path.join(ROOT, 'omega')};omega",
    ]

    if model_dir:
        cmd.extend(["--add-data", f"{model_dir};models/all-MiniLM-L6-v2"])

    hidden_imports = [
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "api.main",
        "api.routes.chat",
        "api.routes.memory",
        "api.routes.context",
        "api.routes.workspaces",
        "api.routes.actions",
        "api.routes.privacy",
        "api.routes.retention",
        "api.routes.omega",
        "api.routes.document",
        "omega.ai.ollama_status",
        "omega.computer.browser_tabs",
        "comtypes",
        "comtypes.client",
        "comtypes.stream",
        "comtypes.gen",
        "comtypes.gen.UIAutomationClient",
        "comtypes.gen.stdole",
        "sentence_transformers",
        "transformers",
        "huggingface_hub",
        "faiss",
        "sklearn.utils._typedefs",
        "sklearn.neighbors._partition_nodes",
        "scipy.special.cython_special",
        "apscheduler.schedulers.background",
        "apscheduler.triggers.cron",
        "apscheduler.triggers.interval",
        "win32gui",
        "win32con",
        "win32api",
        "win32process",
        "win32com.client",
        "pythoncom",
        "pywintypes",
        "docx",
        "pypdf",
        "PIL.Image",
        "PIL.ImageGrab",
        "ollama",
        "dotenv",
        "psutil",
    ]
    for hi in hidden_imports:
        cmd.extend(["--hidden-import", hi])

    for pkg in ("uvicorn", "fastapi", "starlette", "pydantic", "sentence_transformers", "transformers", "faiss", "docx", "pypdf", "ollama", "comtypes"):
        cmd.extend(["--collect-submodules", pkg])

    # Include package metadata needed by transformers/huggingface_hub/importlib.metadata
    for meta_pkg in ("transformers", "sentence-transformers", "huggingface-hub", "tokenizers", "torch", "numpy", "scipy", "fastapi", "uvicorn", "pydantic", "requests", "packaging", "tqdm", "regex", "safetensors", "filelock"):
        cmd.extend(["--copy-metadata", meta_pkg])

    excludes = [
        "PyQt6",
        "PyQt5",
        "PySide6",
        "tkinter",
        "turtle",
        "IPython",
        "ipykernel",
        "jupyter_client",
        "jupyter_core",
        "matplotlib",
        "pytest",
        "playwright",
        "debugpy",
        "Flask",
        "Flask_SocketIO",
    ]
    for ex in excludes:
        cmd.extend(["--exclude-module", ex])

    cmd.append(os.path.join(ROOT, "backend_entry.py"))

    print("[BUILD] Running PyInstaller for omega-backend...")
    subprocess.run(cmd, cwd=ROOT, check=True)

    built_dir = os.path.join(DIST_DIR, "omega-backend")
    if not os.path.exists(os.path.join(built_dir, "omega-backend.exe")):
        raise RuntimeError("PyInstaller build succeeded but omega-backend.exe is missing!")

    os.makedirs(RESOURCES_DIR, exist_ok=True)
    shutil.copy2(os.path.join(ROOT, "config.json"), os.path.join(RESOURCES_DIR, "config.json"))
    if os.path.exists(BACKEND_DEST):
        shutil.rmtree(BACKEND_DEST)
    shutil.copytree(built_dir, BACKEND_DEST)

    print(f"[BUILD] Packaged backend placed at: {BACKEND_DEST}")


if __name__ == "__main__":
    main()
