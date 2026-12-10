"""Reference bytes from AIDE ML 0.2.2's own code (with the OpenAI SDK and httpx of its release-date lock), for the
rebuild's checks. No request leaves the process and no script runs:

    <aide venv>/bin/python -I checks/aide_side.py <run folder> <scratch dir> <scenario.json> <out dir>

<aide venv> has aideml 0.2.2 (installed without dependencies) and the builders' dependencies at the versions of
`runs/2026-12-10-aide-rec1/requirements-lock-py310.txt` (openai 2.7.1, httpx 0.28.1, black 24.3.0, humanize 4.8.0,
pandas 2.1.4, numpy 1.26.2, ...; no torch). Run it from outside that venv's tree; `-I` keeps the scenario's
directory off sys.path.

AIDE runs as `aide <scenario argv>` runs it, through the run folder's launcher (`mouseion_aide.main`, the same
observers the recording uses, so the world log is checked too), with three stand-ins:
- every socket connect fails, and httpx's transport records each request and answers from the scenario's `answers`;
- Interpreter.run returns the scenario's `outputs` (an ExecutionResult: the chunks, exec_time, exception) instead of
  running the script; with `time_line` it appends the line Interpreter.run appends, by Interpreter.run's own code;
- `random` is seeded with the scenario's `seed` (AIDE never seeds it; the world log records its state anyway), and
  backoff's sleeps return at once.

Writes <out dir>/requests.json (method, url, headers, body), req<n>.bin, meta.json, world.jsonl (the observers'
log), journal.json (AIDE's own), and recording.jsonl: the exchange in the recording proxy's format
(proxy/README.md), for run.py replay.
"""
import json
import os
import random
import shutil
import socket
import sys
import time
from pathlib import Path

RUNDIR, SCRATCH = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
SCENARIO, OUT = json.loads(Path(sys.argv[3]).read_text("utf-8")), Path(sys.argv[4]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
attempts = []
_orig_connect = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX:
        return _orig_connect(self, addr)
    attempts.append(repr(addr))
    raise OSError(f"network blocked: {addr!r}")


socket.socket.connect = _connect
work = SCRATCH / SCENARIO["name"]
shutil.rmtree(work, ignore_errors=True)
work.mkdir(parents=True)
os.chdir(work)
KEY = "sk-DUMMY"
os.environ.update({"OPENAI_API_KEY": KEY, "OPENAI_BASE_URL": SCENARIO["base_url"],
                   "MOUSEION_WORLD_LOG": str(OUT / "world.jsonl")})
(OUT / "world.jsonl").unlink(missing_ok=True)

import httpx  # noqa: E402

endpoint_host = SCENARIO["base_url"].split("/")[2].split(":")[0]
seen, answers, recording = [], list(SCENARIO["answers"]), []
clock = [1795600000.0]


def _answer(request):
    body = request.read()
    seen.append({"method": request.method, "url": str(request.url), "headers": dict(request.headers),
                 "body": body.decode("utf-8")})
    if request.url.host != endpoint_host:
        return httpx.Response(503, content=b"offline", request=request)
    a = answers.pop(0) if answers else {"status": 500, "body": {"error": "scenario exhausted"}}
    text = a["body"] if isinstance(a["body"], str) else json.dumps(a["body"], separators=(",", ":"), ensure_ascii=False)
    status = a.get("status", 200)
    path = request.url.path.split("/v1", 1)[1] if "/v1" in request.url.path else request.url.path
    clock[0] += 7.5
    recording.append({"seq": len(recording) + 1, "ts": clock[0], "method": request.method, "path": path,
                      "url_path": "/v1" + path, "req_headers": {}, "req_text": body.decode("utf-8"),
                      "status": status, "resp_headers": {"content-type": "application/json"}, "resp_text": text,
                      "ttfb_s": 1.0, "latency_s": 2.5})
    return httpx.Response(status, headers={"content-type": "application/json"}, content=text.encode(), request=request)


httpx.HTTPTransport.handle_request = lambda self, request: _answer(request)

import backoff._sync  # noqa: E402

backoff._sync.time = type("T", (), {"sleep": staticmethod(lambda s: None), "time": staticmethod(time.time)})

import humanize  # noqa: E402

import aide.interpreter as interp  # noqa: E402

outputs, executed = list(SCENARIO["outputs"]), []


def _run(self, code, reset_session=True):
    """The scenario's answer in Interpreter.run's shape (its last lines, verbatim, for the time line)."""
    executed.append(code)
    o = outputs.pop(0)
    output = list(o["term_out"])
    if o.get("time_line"):
        output.append(f"Execution time: {humanize.naturaldelta(o['exec_time'])} seconds (time limit is "
                      f"{humanize.naturaldelta(self.timeout)}).")
    return interp.ExecutionResult(output, o["exec_time"], o["exc_type"], o["exc_info"],
                                  [tuple(t) for t in o["exc_stack"]] if o["exc_stack"] else o["exc_stack"])


interp.Interpreter.run = _run
interp.Interpreter.cleanup_session = lambda self: None

sys.path.insert(0, str(RUNDIR))
import mouseion_aide  # noqa: E402

random.seed(SCENARIO["seed"])
sys.argv = ["aide", "log_dir=logs", "workspace_dir=workspaces", "exp_name=check", *SCENARIO["argv"]]
err = None
try:
    mouseion_aide.main()
except BaseException as e:  # noqa: BLE001
    err = f"{type(e).__name__}: {e}"

from importlib.metadata import version  # noqa: E402

(OUT / "requests.json").write_text(json.dumps(seen, indent=1, ensure_ascii=False))
(OUT / "recording.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recording))
for i, r in enumerate(x for x in seen if x["method"] == "POST"):
    (OUT / f"req{i + 1}.bin").write_bytes(r["body"].encode("utf-8"))
journal = sorted(work.glob("logs/*/journal.json"))
if journal:
    shutil.copy(journal[0], OUT / "journal.json")
(OUT / "meta.json").write_text(json.dumps({
    "versions": {p: version(p) for p in ("aideml", "openai", "httpx", "black", "humanize", "pandas", "numpy")},
    "python": sys.version.split()[0], "socket_attempts": attempts, "executed": len(executed), "error": err,
    "answers_left": len(answers), "outputs_left": len(outputs)}, indent=1))
print(json.dumps({"scenario": SCENARIO["name"], "requests": len(recording), "error": err,
                  "answers_left": len(answers), "outputs_left": len(outputs)}))
