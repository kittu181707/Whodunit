"""Windows desktop entry point using the existing owner profile."""

import argparse
import logging
import os
import socket
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from ops.console import HOST, create_app
from ops.desktop import DEMO_ORG, Desktop


def launch(fly, root):
    logging.basicConfig(filename=root / "owner.log", level=logging.WARNING)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 8976))
        desktop = Desktop(root / "owner.sqlite", fly)
        desktop.restoring = True
        app = create_app(DEMO_ORG, fly, desktop=desktop)
        server = uvicorn.Server(
            uvicorn.Config(app, log_config=None, proxy_headers=False, access_log=False)
        )

        def start():
            while not server.started:
                time.sleep(0.05)
            threading.Thread(target=desktop.monitor, daemon=True).start()
            webbrowser.open("http://" + HOST + "/")
            desktop.stop.wait()
            server.should_exit = True

        threading.Thread(target=start, daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    from tkinter import messagebox

    parser = argparse.ArgumentParser()
    parser.add_argument("--fly", required=True)
    args = parser.parse_args()
    root = Path(os.environ["LOCALAPPDATA"]) / "Whodunit"
    try:
        if not (root / "fly").is_dir() or not Path(args.fly).is_file():
            raise FileNotFoundError()
        os.environ["FLY_CONFIG_DIR"] = str(root / "fly")
        os.environ["FLY_NO_PROMPT"] = "1"
        launch(args.fly, root)
    except OSError:
        messagebox.showerror(
            "Whodunit",
            "Open the existing owner window at 127.0.0.1:8976 if it is running. Otherwise check the desktop installation and existing Fly profile.",
        )
