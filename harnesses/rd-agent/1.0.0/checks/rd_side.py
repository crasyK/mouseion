"""Reference bytes from R&D-Agent's own code, for the rebuild's checks. Nothing leaves the machine:

    <rd python> -I checks/rd_side.py <launcher> <tasks dir> <competition> <loop n> <scenario> <kernel venv> <out dir>

Runs the recording run's launcher (runs/2026-12-10-rd-agent-rec1/mouseion_rd-agent.py: `rdagent data_science` with its
world-log observers) in process on <competition> from <tasks dir> (make_tasks.py's output). Every socket connect but a
Unix one is refused (and counted); LiteLLM's HTTP client (httpx) is answered by checks/stub.py's <scenario>, so the
model is a script, and the code it "writes" is the stub's own (run with R&D-Agent's conda environment type, whose
Python is <kernel venv>'s: a stand-in `conda` on PATH prints it). Writes <out dir>/mouseion-world.jsonl,
<out dir>/recording.jsonl (the recorder's format: seq, method, url_path, req_headers, req_text, status, resp_text)
and <out dir>/meta.json (versions, socket attempts, the run's exception).
"""
import importlib.util
import json
import os
import shutil
import socket
import sys
from pathlib import Path

LAUNCHER, TASKS, COMP, LOOPS, SCENARIO, KENV, OUT = sys.argv[1:8]
OUT = Path(OUT).resolve()
HERE = Path(__file__).resolve().parent
shutil.rmtree(OUT, ignore_errors=True)
(OUT / "work").mkdir(parents=True)
(OUT / "bin").mkdir()
attempts: list[str] = []
_orig = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX:
        return _orig(self, addr)
    attempts.append(repr(addr))
    raise OSError(f"network blocked: {addr!r}")


socket.socket.connect = _connect
conda = OUT / "bin" / "conda"
conda.write_text('#!/bin/sh\n# stand-in: `conda run -n <env> --no-capture-output env` prints the kernel venv on PATH\n'
                 f'case "$*" in\n  *" env") echo "PATH={Path(KENV).resolve()}/bin:/usr/bin:/bin" ;;\n'
                 '  *) echo "conda stand-in: $*" >&2; exit 1 ;;\nesac\n')
conda.chmod(0o755)
os.environ["PATH"] = f"{OUT / 'bin'}:{os.environ['PATH']}"
os.chdir(OUT / "work")
os.environ.update({
    "CHAT_MODEL": "openai/z-ai/glm-5.3-flash", "OPENAI_API_KEY": "sk-check", "OPENAI_API_BASE": "http://stub:8789/r/check/v1",
    "LITELLM_LOCAL_MODEL_COST_MAP": "True", "DS_SCEN": "rdagent.scenarios.data_science.scen.DataScienceScen",
    "DS_LOCAL_DATA_PATH": str(Path(TASKS).resolve()), "DS_CODER_COSTEER_ENV_TYPE": "conda",
    "REASONING_EFFORT": "high", "EMBEDDING_MODEL": "openai/openai/text-embedding-3-small",
    "DS_CODER_MAX_LOOP": "3", "DS_RUNNER_MAX_LOOP": "1",
    "MOUSEION_WORLD_LOG": str(OUT / "mouseion-world.jsonl"),
})
spec = importlib.util.spec_from_file_location("stub", HERE / "stub.py")
stub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stub)
script = stub.Scenario(SCENARIO)

import httpx  # noqa: E402

lines: list[dict] = []


def _answer(self, request):
    body = request.read().decode()
    seq = len(lines) + 1
    status, ctype, content = script.answer(seq, request.url.path, json.loads(body))
    lines.append({"seq": seq, "method": request.method, "path": request.url.path, "url_path": request.url.path,
                  "req_headers": dict(request.headers), "req_text": body, "status": status,
                  "resp_headers": {"content-type": ctype}, "resp_text": content.decode()})
    return httpx.Response(status, headers={"content-type": ctype}, content=content, request=request)


httpx.HTTPTransport.handle_request = _answer
spec = importlib.util.spec_from_file_location("launcher", LAUNCHER)
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)
sys.argv = ["mouseion_rd-agent.py", "--competition", COMP, "--loop-n", LOOPS]
err = None
try:
    launcher.main()
except BaseException as e:  # noqa: BLE001
    err = f"{type(e).__name__}: {e}"
finally:
    with open(OUT / "recording.jsonl", "w", encoding="utf-8") as f:
        for x in lines:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    import importlib.metadata as md
    (OUT / "meta.json").write_text(json.dumps({
        "versions": {p: md.version(p) for p in ("rdagent", "litellm", "openai", "httpx")},
        "requests": len(lines), "socket_attempts": attempts, "error": err, "scenario": SCENARIO}, indent=1))
    print(json.dumps({"requests": len(lines), "error": err, "socket_attempts": len(attempts)}))
