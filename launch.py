"""Start the local workspace, reusing existing servers when available."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import webbrowser
import threading
from contextlib import redirect_stderr, redirect_stdout

import httpx
import uvicorn

from backend.catalog import router

ROOT = Path(__file__).resolve().parent
WEB = "http://127.0.0.1:8787"
MODEL = "http://127.0.0.1:8089"
RUNTIME = ROOT / ".runtime"
SERVER = RUNTIME / "llama-server.exe"
WEIGHTS = RUNTIME / "Hy-MT3-7B-Q4_K_M.gguf"


def ready(url):
    try:
        return httpx.get(url, timeout=1, trust_env=False).is_success
    except httpx.HTTPError:
        return False


def wait_for(process, url):
    for _ in range(180):
        if process.poll() is not None:
            raise RuntimeError(f"Server exited with code {process.returncode}. Check its log in data.")
        if ready(url):
            return
        time.sleep(1)
    raise RuntimeError(f"Timed out starting {url}")


def launch():
    os.chdir(ROOT)
    Path("data").mkdir(exist_ok=True)
    stop = Path("data/stop.request")
    if "--stop" in sys.argv:
        stop.touch()
        return
    processes = []
    env = os.environ.copy()
    try:
        if "--test" in sys.argv and ready(WEB + "/api/terms"):
            raise RuntimeError("Stop Fjala before running the live tests.")
        if not ready(WEB + "/api/terms"):
            stop.unlink(missing_ok=True)
            if not Path("dist/index.html").exists():
                raise RuntimeError("Build the frontend first with npm run build.")
            if (SERVER.exists() and "--external" not in sys.argv
                    and not ready(MODEL + "/health")):
                print("Starting local models…", flush=True)
                os.environ["FJALA_API_KEY"] = env["FJALA_API_KEY"] = secrets.token_urlsafe(32)
                os.environ["FJALA_KEY_URL"] = env["FJALA_KEY_URL"] = MODEL + "/v1"
                if "--hy-only" in sys.argv:
                    if not WEIGHTS.exists():
                        raise RuntimeError("Hy-MT3 is not installed. Start without --hy-only.")
                    with open("data/model.log", "w", encoding="utf-8") as log:
                        process = subprocess.Popen([str(SERVER),"-m",str(WEIGHTS),"--alias","Hy-MT3-7B",
                            "-ngl","99","-c","4096","-np","1","--host","127.0.0.1","--port","8089","--no-ui"],
                            stdout=log,stderr=log,env={**env,"LLAMA_API_KEY":env["FJALA_API_KEY"]})
                    processes.append(process)
                    wait_for(process, MODEL + "/health")
                else:
                    router.managed=True
                    try:
                        router.reload()
                    except ValueError as exc:
                        print(exc,flush=True)  # Keep model management accessible.
            if "--test" in sys.argv:
                env["FJALA_LIVE"] = "1"
                raise SystemExit(subprocess.call([sys.executable, "-X", "utf8", "-m", "pytest", "-q"], env=env))
            # Keep ownership of the router in the application process so model
            # changes can restart inference without disturbing the web app.
            console=sys.stdout
            def monitor():
                while not server.started and not server.should_exit:
                    time.sleep(.1)
                if server.started:
                    print("Fjala is ready at "+WEB+"\nKeep this window open. Press Ctrl+C to stop.",
                          file=console,flush=True)
                    if "--no-browser" not in sys.argv:
                        webbrowser.open(WEB)
                while not server.should_exit:
                    if stop.exists():
                        stop.unlink(missing_ok=True)
                        server.should_exit=True
                    time.sleep(.5)
            with open("data/app.log","w",encoding="utf8") as log, redirect_stderr(log), redirect_stdout(log):
                server=uvicorn.Server(uvicorn.Config("backend.main:app",host="127.0.0.1",port=8787))
                threading.Thread(target=monitor,daemon=True).start()
                server.run()
            return
        print("Fjala is ready at " + WEB, flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(WEB)
    except KeyboardInterrupt:
        pass
    finally:
        router.stop()
        for p in reversed(processes):
            if p.poll() is None:
                p.terminate()
                p.wait()


if __name__ == "__main__":
    launch()
