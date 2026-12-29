"""`make demo`: start the API and the built frontend, wait until both answer, shut both down on exit."""
import os
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser

from app import config

API_PORT = os.environ.get("LIFEGRAPH_API_PORT", "8000")
WEB_PORT = os.environ.get("LIFEGRAPH_WEB_PORT", "5173")


def wait(url, process):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback only
    for _ in range(150):
        if process.poll() is not None:
            sys.exit(f"A server stopped during startup (exit {process.returncode}). Is the port already in use?")
        try:
            opener.open(url, timeout=1)
            return
        except OSError:
            time.sleep(0.2)
    sys.exit(f"Timed out waiting for {url}")


def main():
    frontend = config.ROOT / "frontend"
    if not (frontend / "dist" / "index.html").exists():
        sys.exit("Frontend is not built. Run `make setup` first.")
    env = {**os.environ, "LIFEGRAPH_API_PORT": API_PORT}
    procs = []

    def stop(*_):
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        print("Starting LifeGraph API…")
        procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                                       "--port", API_PORT, "--log-level", "warning"], cwd=config.ROOT / "backend", env=env))
        wait(f"http://127.0.0.1:{API_PORT}/api/health", procs[0])
        print("Starting frontend…")
        procs.append(subprocess.Popen(["node", "node_modules/vite/bin/vite.js", "preview", "--port", WEB_PORT,
                                       "--strictPort", "--logLevel", "warn"], cwd=frontend, env=env))
        url = f"http://127.0.0.1:{WEB_PORT}"
        wait(url, procs[1])
        print(f"\n  OVAHX LifeGraph is running at {url}\n  SYNTHETIC DATA only. Press Ctrl+C to stop.\n", flush=True)
        if not os.environ.get("NO_OPEN"):
            webbrowser.open(url)
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop()


if __name__ == "__main__":
    main()
