"""Start Aider 0.86.2's own `aider.main.main()` with the given argv, every connection but one refused.

    <aider venv>/bin/python -I aider_jailed.py <allowed port> <guard log> [--late-summarizer S] -- <aider argv...>

Run by capture.py inside netjail (loopback only, DNS refused and logged). This module is a second guard at the Python
level, so the static check's log names what Aider and LiteLLM tried: DNS lookups of anything but 127.0.0.1 and
connects to anything but 127.0.0.1:<allowed port> (the test recorder) are refused and logged; the error makes LiteLLM
fall back to its bundled cost map, Aider cache an empty price map and skip its version check, as in a container
without internet. Nothing of Aider's is patched: this file only installs the guard and calls main().

--late-summarizer S delays the start of Aider's summarizer thread (a thread whose target is
Coder.summarize_worker) by S seconds, so the main thread appends the commit note before the worker copies the
history: the other side of the race research/aider-versions/compaction.md §3 describes. Timing only; Aider's code
runs as shipped.
"""
import json
import socket
import sys
import threading
import time

PORT, LOG = int(sys.argv[1]), sys.argv[2]
ARGV = sys.argv[sys.argv.index("--") + 1:]
OPTS = sys.argv[3:sys.argv.index("--")]
LATE = float(OPTS[OPTS.index("--late-summarizer") + 1]) if "--late-summarizer" in OPTS else 0.0
_lock = threading.Lock()


def _log(rec):
    with _lock, open(LOG, "a") as f:
        f.write(json.dumps({"t": round(time.time(), 3), **rec}) + "\n")


_getaddrinfo = socket.getaddrinfo
_connect = socket.socket.connect
_connect_ex = socket.socket.connect_ex


def getaddrinfo(host, *a, **k):
    if host in ("127.0.0.1", b"127.0.0.1"):
        return _getaddrinfo(host, *a, **k)
    _log({"refused": "dns", "host": str(host)})
    raise socket.gaierror(socket.EAI_NONAME, "refused by the static check")


def _ok(addr):
    return isinstance(addr, tuple) and addr[:2] == ("127.0.0.1", PORT) or not isinstance(addr, tuple)


def connect(self, addr):
    if not _ok(addr):
        _log({"refused": "connect", "addr": repr(addr)})
        raise OSError(101, "refused by the static check")
    return _connect(self, addr)


def connect_ex(self, addr):
    if not _ok(addr):
        _log({"refused": "connect", "addr": repr(addr)})
        return 101
    return _connect_ex(self, addr)


socket.getaddrinfo = getaddrinfo
socket.socket.connect = connect
socket.socket.connect_ex = connect_ex

if LATE:
    _run = threading.Thread.run

    def run(self):
        target = getattr(self, "_target", None)
        if getattr(target, "__name__", "") == "summarize_worker":
            _log({"late_summarizer": LATE})
            time.sleep(LATE)
        return _run(self)

    threading.Thread.run = run

sys.argv = ["aider", *ARGV]
from aider.main import main  # noqa: E402

try:
    rc = main()
except SystemExit as e:
    rc = e.code
_log({"exit": repr(rc)})
sys.exit(0 if rc in (None, 0) else 1)
