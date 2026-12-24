from __future__ import annotations

import sys
import time

from libraryai.ai_manager import start_setup, setup_status


def main() -> int:
    print("LibraryAI is installing its private local AI engine and vision model.")
    print("This requires an internet connection and approximately 8 GB of free disk space.")
    print("The model download is about 3.2 GB. Please keep this installer window open.\n", flush=True)
    start_setup()
    last_line = None
    while True:
        state = setup_status()
        status = state.get("status")
        stage = state.get("stage") or "Preparing local AI"
        percent = state.get("percent")
        message = state.get("message") or ""
        line = f"{stage}: {percent}%" if isinstance(percent, int) and percent else stage
        if message:
            line += f" — {message}"
        if line != last_line:
            print(line, flush=True)
            last_line = line
        if status == "ready" and state.get("model_ready"):
            print("\nLocal AI installation completed successfully.", flush=True)
            return 0
        if status == "error":
            print("\nAI installation could not finish: " + str(state.get("error") or message), flush=True)
            print("You can retry from LibraryAI after installation.", flush=True)
            return 1
        time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())
