"""The plumbing of a static check's capture: the original runs (jailed, by the entry's `capture.py`) against a test
instance of Mouseion's recorder (`proxy/recorder.py`) in front of the KIT stub, all on 127.0.0.1.

    stub, rec, url = start(run_dir, "codex-s1", stub_script=HERE / "kit_stub.py")
    try: ...                       # the original against `url`
    finally: stop(stub, rec)
    lines = keep(run_dir, "codex-s1")   # copies the recorder's file to <run>/recording.jsonl

`start` writes `<run>/proxy/{key,env}`, `<run>/script.json` must already hold the scenario.
"""
from __future__ import annotations

import json
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import MOUSEION

RECORDER = MOUSEION / "proxy" / "recorder.py"
KEY = "mouseion-static-check-key-0123456789"  # a dummy key for the test proxy (never a real one)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_port(port: int, t: float = 10.0) -> None:
    end = time.time() + t
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    raise SystemExit(f"port {port} never opened")


def start(run: Path, trial: str, *, stub_script: Path, upstream_path: str = "/v1",
          recorder_args: list[str] | None = None) -> tuple[subprocess.Popen, subprocess.Popen, str]:
    """The stub (on `<run>/script.json`, logging to `<run>/stub.jsonl`) and the recorder in front of it (writing
    `<run>/rec/<trial>.jsonl`); returns both and the trial's base URL (`http://127.0.0.1:<port>/r/<trial>/v1`)."""
    for d in ("rec", "proxy"):
        (run / d).mkdir(parents=True, exist_ok=True)
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    p_stub, p_rec = free_port(), free_port()
    stub = subprocess.Popen([sys.executable, "-I", str(stub_script), "--listen", f"127.0.0.1:{p_stub}",
                             "--script", str(run / "script.json"), "--log", str(run / "stub.jsonl")])
    rec = subprocess.Popen([sys.executable, "-I", str(RECORDER), "--listen", f"127.0.0.1:{p_rec}",
                            "--upstream", f"http://127.0.0.1:{p_stub}{upstream_path}", "--upstream-key-env",
                            "KIT_AI_API_KEY", "--env-file", str(run / "proxy" / "env"), "--key-file",
                            str(run / "proxy" / "key"), "--out", str(run / "rec"), *(recorder_args or [])],
                           stderr=open(run / "proxy" / "recorder.out", "w"))
    wait_port(p_stub)
    wait_port(p_rec)
    return stub, rec, f"http://127.0.0.1:{p_rec}/r/{trial}/v1"


def stop(stub: subprocess.Popen, rec: subprocess.Popen) -> None:
    """The recorder first (SIGTERM: it writes its last lines), then the stub."""
    rec.send_signal(signal.SIGTERM)
    try:
        rec.wait(10)
    except subprocess.TimeoutExpired:
        rec.kill()
    stub.kill()
    stub.wait()


def keep(run: Path, trial: str) -> list[dict[str, Any]] | None:
    """Copy the trial's recording to `<run>/recording.jsonl` and return its lines (None: nothing recorded)."""
    src = run / "rec" / f"{trial}.jsonl"
    if not src.exists():
        return None
    shutil.copy(src, run / "recording.jsonl")
    return [json.loads(x) for x in src.read_text().split("\n") if x.strip()]
