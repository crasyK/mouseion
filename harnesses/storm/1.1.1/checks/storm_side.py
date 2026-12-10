"""Reference bytes from STORM's own code, for the rebuild's checks. Nothing leaves the machine:

    <storm venv>/bin/python checks/storm_side.py <topic> <vector store> <base url> <out dir>

Runs the recording run's launcher (runs/2026-12-10-storm-rec1/mouseion_storm.py `run`, STORM's README pipeline with
its world-log observers) on <topic>, every non-loopback socket connect refused (and counted), the model endpoint at
<base url> (the test recorder in front of checks/storm_stub.py, both on 127.0.0.1), the world log at
<out dir>/mouseion-world.jsonl. Settings as the launcher reads them from the environment (STORM_ARGS,
STORM_MAX_TOKENS). Not `-I`: PYTHONHASHSEED must reach the interpreter (first_check.py sets it).
Writes <out dir>/meta.json (versions, socket attempts, exit).
"""
import json
import os
import socket
import sys
from pathlib import Path

TOPIC, STORE, BASE, OUT = sys.argv[1], sys.argv[2], sys.argv[3], Path(sys.argv[4]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
attempts = []
_orig_connect = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX or (isinstance(addr, tuple) and addr[0] in ("127.0.0.1", "::1", "localhost")):
        return _orig_connect(self, addr)
    attempts.append(repr(addr))
    raise OSError(f"network blocked: {addr!r}")


socket.socket.connect = _connect
socket.socket.connect_ex = lambda self, addr: (_connect(self, addr), 0)[1]
_orig_gai = socket.getaddrinfo


def _gai(host, *a, **kw):
    if host in ("127.0.0.1", "::1", "localhost", None):
        return _orig_gai(host, *a, **kw)
    attempts.append(f"dns {host!r}")
    raise socket.gaierror(-2, "Name or service not known")


socket.getaddrinfo = _gai
os.environ["OPENAI_BASE_URL"] = BASE
os.environ["OPENAI_API_KEY"] = "mouseion-static-check-key-0123456789"
os.environ["MOUSEION_WORLD_LOG"] = str(OUT / "mouseion-world.jsonl")
os.environ["STORM_WORK"] = str(OUT / "work")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
sys.path.insert(0, os.environ.get("STORM_RUNDIR", str(Path(__file__).resolve().parents[4] / "runs" / "2026-12-10-storm-rec1")))
import mouseion_storm  # noqa: E402

code = mouseion_storm.main(["run", TOPIC, "--vector-store", STORE, "--out", str(OUT)])
from importlib.metadata import version  # noqa: E402

(OUT / "meta.json").write_text(json.dumps({
    "versions": {p: version(p) for p in ("knowledge-storm", "dspy-ai", "litellm", "openai", "httpx")},
    "python": sys.version.split()[0], "socket_attempts": attempts, "exit": code}, indent=1))
print(json.dumps({"exit": code, "socket_attempts": len(attempts)}))
