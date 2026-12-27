"""Run from the project directory with python start.py."""

import argparse
import socket
import threading
import webbrowser
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not (Path(__file__).parent / "node_modules/three/build/three.module.js").is_file():
        raise SystemExit("请先在项目目录运行 npm ci --ignore-scripts")
    import uvicorn

    from studio.server import app

    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", args.port))
        except OSError:
            # Another application (or a previous session) may already own the default port.
            if args.port != 8765:
                raise
            sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        print(f"Form Studio   {url}", flush=True)
        if not args.no_browser:
            threading.Timer(1, webbrowser.open, args=[url]).start()
        config = uvicorn.Config(app, access_log=False, log_level="warning")
        uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
