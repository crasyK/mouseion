"""Reference bytes from mini-swe-agent 2.4.6's own code (with the LiteLLM and OpenAI SDK Harbor would install), for the
rebuild's checks. No request leaves the process and no command runs:

    strace -f -qq -e trace=connect -e inject=connect:error=ENETUNREACH -o /dev/null \\
      <mini venv>/bin/python -I checks/mini_side.py <scratch dir> <scenario.json> <out dir>

(strace's injection makes every connect() fail at the system-call level: LiteLLM 1.111.0 fetches its model cost map
at import through a Rust extension, which Python-level socket patches don't see.) Run it from outside the mini venv's
tree; `-I` keeps the scenario's directory off sys.path.

mini-swe-agent is driven exactly as `mini-swe-agent --yolo --exit-immediately --cost-limit 0 -c mini -c …` builds it
(run/mini.py's config merge, get_model, get_environment('local'), get_agent(default 'interactive')), with Harbor
0.27.0's config specs for `--api-format openai_chat_completions --ak reasoning_effort=…`. Two stand-ins:
- httpx's transports record each request and answer from the scenario's `answers` (a request to another host, as
  LiteLLM's cost-map fetch in older versions, gets 503 and uses no answer);
- LocalEnvironment's `_run` returns the scenario's `outputs` (or raises subprocess.TimeoutExpired) instead of running
  anything; LocalEnvironment.execute's own logic (exception text, the submit check) runs as shipped.
`platform.uname` can be fixed by the scenario (`uname`), so a recorded trial's machine can be reproduced.

Writes <out dir>/requests.json (method, url, headers, body), req<n>.bin, meta.json, and recording.jsonl: the exchange in
the recording proxy's format (proxy/README.md), for run.py replay.
"""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

SCRATCH, SCENARIO, OUT = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text("utf-8")), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
attempts = []
_orig_connect = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX:
        return _orig_connect(self, addr)
    attempts.append(repr(addr))
    raise OSError(f"network blocked: {addr!r}")


socket.socket.connect = _connect
for d in ("home", "cfg", "app"):
    (SCRATCH / d).mkdir(parents=True, exist_ok=True)
KEY = "sk-DUMMY"
os.environ.update({"HOME": str(SCRATCH / "home"), "MSWEA_GLOBAL_CONFIG_DIR": str(SCRATCH / "cfg"),
                   "MSWEA_CONFIGURED": "true", "MSWEA_COST_TRACKING": "ignore_errors", "OPENAI_API_KEY": KEY,
                   "OPENAI_BASE_URL": SCENARIO["base_url"], "MINI_SWE_AGENT_MODEL_API_KEY_JSON": json.dumps(KEY)})
os.environ.update(SCENARIO.get("env", {}))
os.chdir(SCRATCH / "app")
if SCENARIO.get("uname"):
    import platform
    _u = SCENARIO["uname"]
    platform.uname = lambda: platform.uname_result(_u["system"], "node", _u["release"], _u["version"], _u["machine"])
for name, text in SCENARIO.get("files", {}).items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(text)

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


async def _async_answer(self, request):
    await request.aread()
    return _answer(request)


httpx.AsyncHTTPTransport.handle_async_request = _async_answer

import minisweagent.environments.local as local  # noqa: E402

outputs, executed = list(SCENARIO["outputs"]), []


def _run(command, cwd, env, timeout):
    executed.append({"command": command, "timeout": timeout})
    o = outputs.pop(0)
    if o.get("timeout"):
        raise subprocess.TimeoutExpired(command, timeout, output=o.get("stdout", ""))
    return subprocess.CompletedProcess(command, o.get("returncode", 0), stdout=o["stdout"])


local._run = _run

from minisweagent.agents import get_agent  # noqa: E402
from minisweagent.config import get_config_from_spec  # noqa: E402
from minisweagent.environments import get_environment  # noqa: E402
from minisweagent.models import get_model  # noqa: E402
from minisweagent.utils.serialize import UNSET, recursive_merge  # noqa: E402

# Harbor 0.27.0's specs (research/mini-swe-agent-versions/harbor.md §4), the key given as the shell expands it
specs = SCENARIO.get("specs") or [
    "mini", "model.model_kwargs.timeout=3600", f"model.model_kwargs.extra_headers.X-Session-ID={SCENARIO['session']}",
    f"model.model_kwargs.reasoning_effort={SCENARIO['effort']}", f"model.model_kwargs.api_key={json.dumps(KEY)}",
    "model.model_kwargs.custom_llm_provider=openai", "model.model_class=litellm",
    f"model.model_kwargs.api_base={SCENARIO['base_url']}"]
configs = [get_config_from_spec(s) for s in specs]
configs.append({"run": {"task": SCENARIO["task"]},
                "agent": {"agent_class": UNSET, "mode": "yolo", "cost_limit": 0.0, "confirm_exit": False,
                          "output_path": OUT / "trajectory.json"},
                "model": {"model_class": UNSET, "model_name": SCENARIO["model"]},
                "environment": {"environment_class": UNSET}})
config = recursive_merge(*configs)
model = get_model(config=config.get("model", {}))
env = get_environment(config.get("environment", {}), default_type="local")
agent = get_agent(model, env, config.get("agent", {}), default_type="interactive")
err = None
try:
    agent.run(config["run"]["task"])
except Exception as e:  # noqa: BLE001
    err = f"{type(e).__name__}: {e}"

from importlib.metadata import version  # noqa: E402

(OUT / "requests.json").write_text(json.dumps(seen, indent=1, ensure_ascii=False))
(OUT / "recording.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recording))
for i, r in enumerate(x for x in seen if x["method"] == "POST"):
    (OUT / f"req{i + 1}.bin").write_bytes(r["body"].encode("utf-8"))
(OUT / "meta.json").write_text(json.dumps({
    "versions": {p: version(p) for p in ("mini-swe-agent", "litellm", "openai", "httpx", "jinja2")},
    "python": sys.version.split()[0], "socket_attempts": attempts, "executed": executed, "error": err,
    "exit": agent.messages[-1].get("extra", {}), "answers_left": len(answers), "outputs_left": len(outputs)}, indent=1))
print(json.dumps({"requests": len(recording), "error": err, "exit": agent.messages[-1].get("extra", {}).get("exit_status")}))
