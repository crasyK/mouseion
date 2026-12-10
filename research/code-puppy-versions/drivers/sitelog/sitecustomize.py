# Research only: log every host name the process tries to resolve or connect to (the jail refuses them anyway).
import os, socket, sys, traceback
_log = os.environ.get("CP_HOSTLOG")
_orig = socket.getaddrinfo
def _gai(host, *a, **k):
    if _log:
        stack = [f"{f.filename.split('site-packages/')[-1]}:{f.lineno}" for f in traceback.extract_stack(limit=14)[:-1]]
        with open(_log, "a") as fh:
            fh.write(f"getaddrinfo {host!r} {a[:1]!r} pid={os.getpid()} stack={stack[-8:]}\n")
    return _orig(host, *a, **k)
socket.getaddrinfo = _gai
