from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    dist_root = Path(os.environ.get("LIBRARYAI_SMOKE_DIST_DIR", str(root / "dist"))).resolve()
    candidates = [
        dist_root / "LibraryAI.app" / "Contents" / "MacOS" / "LibraryAI",
        dist_root / "LibraryAI" / "LibraryAI.exe",
        dist_root / "LibraryAI" / "LibraryAI",
    ]
    executable = next((path for path in candidates if path.is_file()), None)
    if executable is None:
        raise SystemExit("Native LibraryAI executable was not found. Expected a Windows/Linux dist/LibraryAI binary or macOS dist/LibraryAI.app bundle.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="libraryai-smoke-") as data:
        env = os.environ.copy()
        env["LIBRARYAI_HOST"] = "127.0.0.1"
        env["LIBRARYAI_PORT"] = str(port)
        env["LIBRARYAI_DATA_DIR"] = data
        env["LIBRARYAI_OPEN_BROWSER"] = "0"
        env["LIBRARYAI_DISABLE_AI_AUTOSTART"] = "1"
        process = subprocess.Popen([str(executable)], cwd=str(executable.parent),
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True)
        try:
            deadline = time.monotonic() + 45
            last_error = ""
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    output = process.stdout.read() if process.stdout else ""
                    raise SystemExit(f"Packaged app exited early ({process.returncode}).\n{output[-8000:]}")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                    if payload.get("status") == "ok":
                        print(f"Frozen application smoke test passed: {payload}")
                        return 0
                except Exception as exc:
                    last_error = str(exc)
                time.sleep(0.5)
            if process.poll() is None:
                process.terminate()
            try:
                output, _ = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                output, _ = process.communicate(timeout=5)
            raise SystemExit(f"Packaged app did not become healthy: {last_error}\\n{(output or '')[-8000:]}")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
