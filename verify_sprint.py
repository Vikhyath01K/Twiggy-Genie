"""Run local TCP checks on an ephemeral port with a disposable database."""
from contextlib import contextmanager
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

import httpx
import uvicorn


@contextmanager
def isolated(live):
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        os.environ["DB"] = os.path.join(folder, "test.db")
        if not live:
            os.environ["LLM_ENABLED"] = "false"
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        os.environ["BASE_URL"] = base
        server = uvicorn.Server(uvicorn.Config("app:app", log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("Server startup failed")
                time.sleep(.05)
            else:
                raise TimeoutError("Server startup timeout")
            yield base
        finally:
            server.should_exit = True
            thread.join()


def main(live):
    with isolated(live) as base:
        if live:
            from check_gemini import check
            with httpx.Client(base_url=base, timeout=35, trust_env=False) as client:
                check(client)
        else:
            os.environ["EVAL_OUTPUT"] = os.path.join(os.path.dirname(os.environ["DB"]), "verification.json")
            for script in ("smoke.py", "evaluate.py"):
                subprocess.run([sys.executable, "-X", "utf8", script], check=True)


if __name__ == "__main__":
    main(sys.argv[1:] == ["--live"])
