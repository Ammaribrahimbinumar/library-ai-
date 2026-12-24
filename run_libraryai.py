from __future__ import annotations

import os
import threading
import webbrowser

import uvicorn

from libraryai.config import host, port
from libraryai.main import app


def main() -> None:
    bind_host = host()
    bind_port = port()
    open_browser = os.environ.get("LIBRARYAI_OPEN_BROWSER", "1").strip().lower()
    if open_browser not in {"0", "false", "no", "off"}:
        browser_host = "127.0.0.1" if bind_host in {"0.0.0.0", "::"} else bind_host
        url = f"http://{browser_host}:{bind_port}"
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    # Packaged GUI/console=False builds may have sys.stderr=None. Disable Uvicorn's
    # default dictConfig formatter, which calls stderr.isatty() during startup.
    uvicorn.run(app, host=bind_host, port=bind_port, reload=False, log_config=None)


if __name__ == "__main__":
    main()
