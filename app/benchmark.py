"""One shared, rate-limited dispatch benchmark per web process."""
import json
import logging
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from .auth import fail

_lock = threading.Lock()
_state = {"state": "idle"}
_report = None
_next_run = 0


def _run():
    global _report, _state
    try:
        ram = "/dev/shm" if os.access("/dev/shm",os.W_OK) else None
        with TemporaryDirectory(prefix="tomato-load-", dir=ram) as temp:
            path = Path(temp) / "progress.json"
            with _lock:
                _report = path
            env = dict(PATH=os.defpath, ENABLE_EVAL="1", RUN_WORKER="1",
                       WEBHOOK_SECRET=secrets.token_hex(32), JWT_SECRET=secrets.token_hex(32),
                       BASE_URL="http://sandbox.local", DB_PATH=str(Path(temp) / "run.db"),
                       REPORT_PATH=str(path), PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run([sys.executable, "-m", "scripts.benchmark"], env=env,
                                    capture_output=True, timeout=125, check=True, text=True)
            state = json.loads(result.stdout)
    except subprocess.CalledProcessError as err:
        logging.error("Simulation exited early: %s", err.stderr[-1200:])
        state = {"state": "error"}
    except Exception:
        logging.exception("Demo simulation failed")
        state = {"state": "error"}
    with _lock:
        _report = None
        _state = state


def simulation(start=False):
    global _next_run, _state
    with _lock:
        if start and _state["state"] != "running":
            if time.monotonic() < _next_run:
                fail(429, "simulator_busy", "One simulation every two minutes. Please try again shortly.")
            _state = {"state": "running", "created": 0, "delivered": 0}
            _next_run = time.monotonic() + 120
            threading.Thread(target=_run, name="benchmark", daemon=True).start()
        if _report:
            try:
                return {**_state, **json.loads(_report.read_text())}
            except FileNotFoundError:
                pass
        return _state.copy()
