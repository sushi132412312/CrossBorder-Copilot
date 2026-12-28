"""Install pinned Windows assets on request and own the local inference process."""
import hashlib
import json
import os
import platform
import secrets
import shutil
import socket
import subprocess
import time
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path

LOCAL = Path(__file__).resolve().parent / ".local"
SERVER = LOCAL / "llama" / "llama-server.exe"
WEIGHTS = LOCAL / "qwen.gguf"
MODEL = "Qwen2.5-1.5B-Instruct"
ASSETS = [
    (WEIGHTS,
     "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/"
     "91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf",
     "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"),
    (LOCAL / "llama.zip",
     "https://github.com/ggml-org/llama.cpp/releases/download/b13741/llama-b13741-bin-win-cpu-x64.zip",
     "dd28a4ee4d7915d3b41505f4d7319091707874d8fdfe9d1420a238f465793b03"),
]


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def install():
    if os.name != "nt" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise SystemExit("This installer targets Windows x64. See README for other providers.")
    LOCAL.mkdir(exist_ok=True)
    for dest, url, expected in ASSETS:
        if dest.exists() and digest(dest) == expected:
            continue
        part = dest.with_suffix(".partial")
        print(f"Downloading {dest.name} ...", flush=True)
        with urllib.request.urlopen(url, timeout=180) as response, part.open("wb") as output:
            shutil.copyfileobj(response, output, 1024 * 1024)
        if digest(part) != expected:
            raise SystemExit(f"Checksum mismatch for {dest.name}. Installation stopped.")
        part.replace(dest)
    with zipfile.ZipFile(LOCAL / "llama.zip") as archive:
        archive.extractall(SERVER.parent)
    print("Model and runtime verified. Run python app.py --local --open")


@contextmanager
def local_server():
    if not SERVER.exists() or not WEIGHTS.exists():
        raise SystemExit("Run python local_model.py first to install Qwen and llama.cpp.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    key = secrets.token_urlsafe(24)
    cmd = [str(SERVER), "-m", str(WEIGHTS), "-a", MODEL, "--host", "127.0.0.1",
           "--port", str(port), "-c", "4096", "-np", "1", "-t", "4", "--jinja",
           "--no-webui", "--api-key", key]
    print("Loading local Qwen ...", flush=True)
    with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
        try:
            for _ in range(180):
                if process.poll() is not None:
                    raise RuntimeError("llama-server exited while loading the model.")
                try:
                    with urllib.request.urlopen(base + "/health", timeout=1) as reply:
                        if json.load(reply).get("status") == "ok":
                            break
                except OSError:
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("Local model startup timed out.")
            os.environ.update(COPILOT_API_KEY=key, COPILOT_MODEL=MODEL, COPILOT_BASE_URL=base+"/v1")
            yield
        finally:
            if process.poll() is None:
                process.terminate()


if __name__ == "__main__":
    install()
