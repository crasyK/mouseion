"""SWE-agent's own bytes, offline. Drives `sweagent run` as Harbor 0.27.0 starts it (the exact CLI args, the patched
runtime-effective.yaml), through SWE-agent's own config parsing, agent, tools, history processors, LiteLLM and the
OpenAI SDK. Two stand-ins: httpx/httpx2 transports record each request and answer from the scenario; a fake SWEEnv
records each shell command and answers from the scenario (nothing runs). Run under
  strace -f -qq -e trace=connect -e inject=connect:error=ENETUNREACH -o /dev/null <venv>/bin/python -I swe_side.py \
      <scratch dir> <scenario.json> <out dir>
"""
import asyncio
import faulthandler
faulthandler.dump_traceback_later(90, exit=True)
import json
import os
import socket
import sys
from pathlib import Path

SCRATCH, SCENARIO, OUT = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text("utf-8")), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
SCRATCH.mkdir(parents=True, exist_ok=True)
_orig_connect = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX:
        return _orig_connect(self, addr)
    raise OSError(f"network blocked: {addr!r}")


socket.socket.connect = _connect
KEY = "sk-DUMMY"
BASE = SCENARIO.get("base_url", "http://192.0.2.1:8788/r/fix-git__AbCdEfG/v1")
os.environ.update({"HOME": str(SCRATCH), "OPENAI_API_KEY": KEY, "OPENAI_BASE_URL": BASE, "SWE_AGENT_MODEL_API_KEY": KEY,
                   "LITELLM_LOCAL_MODEL_COST_MAP": "True"})
os.environ.update(SCENARIO.get("env", {}))
os.chdir(SCRATCH)
(SCRATCH / "logs").mkdir(exist_ok=True)
ps = SCRATCH / "problem_statement.md"
ps.write_text(SCENARIO["instruction"] + "\n")  # Harbor's heredoc adds the newline

seen, answers, recording = [], list(SCENARIO["answers"]), []
clock = [1795600000.0]
endpoint_host = BASE.split("/")[2].split(":")[0]


def _answer_sync(method, url, headers, body, host, path):
    seen.append({"method": method, "url": url, "headers": headers, "body": body.decode("utf-8")})
    if host != endpoint_host:
        return 503, b"offline"
    a = answers.pop(0) if answers else {"status": 500, "body": {"error": "scenario exhausted"}}
    text = a["body"] if isinstance(a["body"], str) else json.dumps(a["body"], separators=(",", ":"), ensure_ascii=False)
    status = a.get("status", 200)
    p = path.split("/v1", 1)[1] if "/v1" in path else path
    clock[0] += 7.5
    recording.append({"seq": len(recording) + 1, "ts": clock[0], "method": method, "path": p, "url_path": "/v1" + p,
                      "req_headers": {}, "req_text": body.decode("utf-8"), "status": status,
                      "resp_headers": {"content-type": "application/json"}, "resp_text": text,
                      "ttfb_s": 1.0, "latency_s": 2.5})
    return status, text.encode()


for modname in ("httpx", "httpx2"):
    try:
        mod = __import__(modname)
    except ImportError:
        continue

    def _mk(mod):
        def handle(self, request):
            body = request.read()
            st, content = _answer_sync(request.method, str(request.url), dict(request.headers), body, request.url.host,
                                       request.url.path)
            return mod.Response(st, headers={"content-type": "application/json"}, content=content, request=request)

        async def ahandle(self, request):
            await request.aread()
            return handle(self, request)
        return handle, ahandle

    h, ah = _mk(mod)
    mod.HTTPTransport.handle_request = h
    mod.AsyncHTTPTransport.handle_async_request = ah

# no real waiting in retries
import tenacity.nap  # noqa: E402
waits = []
import types  # noqa: E402
tenacity.nap.time = types.SimpleNamespace(sleep=lambda s: waits.append(('tenacity', round(s, 3))))
import openai._base_client as _obc  # noqa: E402
_obc.time = types.SimpleNamespace(sleep=lambda s: waits.append(('openai', round(s, 3))), time=_obc.time.time, monotonic=_obc.time.monotonic)
import time as _time  # noqa: E402
_real_sleep = _time.sleep

from swerex.exceptions import BashIncorrectSyntaxError, CommandTimeoutError  # noqa: E402

import sweagent  # noqa: E402
from sweagent.agent.agents import get_agent_from_config  # noqa: E402
from sweagent.run.common import BasicCLI  # noqa: E402
from sweagent.run.run_single import RunSingleConfig  # noqa: E402

args = [
    "--agent.model.name=openai/kit.glm-5.3-flash", f"--problem_statement.path={ps}", "--env.deployment.type=local",
    f"--output_dir={SCRATCH / 'out'}", "--env.repo.type=preexisting", f"--env.repo.repo_name={SCENARIO.get('repo', '/app')}",
    f"--config={SCENARIO['config']}", "--agent.model.completion_kwargs",
    json.dumps(SCENARIO.get("completion_kwargs", {"custom_llm_provider": "openai", "reasoning_effort": "high"})),
    f"--agent.model.api_key={KEY}", f"--agent.model.api_base={BASE}",
] + SCENARIO.get("extra_args", [])
config = BasicCLI(RunSingleConfig).get_config(args)
(OUT / "config.json").write_text(config.model_dump_json(indent=1))
agent = get_agent_from_config(config.agent)

outputs, executed = list(SCENARIO["outputs"]), []
state = {"working_dir": SCENARIO.get("working_dir", "/app")}
files = {}


class _Runtime:
    async def upload(self, req):
        executed.append({"upload": [req.source_path.split("site-packages/")[-1], req.target_path]})

    async def execute(self, cmd):
        executed.append({"execute": cmd.command})


class _Deployment:
    runtime = _Runtime()

    async def is_alive(self, timeout=None):
        return True


class _Repo:
    def __init__(self, cfg):
        self.repo_name = cfg.repo_name
        self.base_commit = cfg.base_commit


class FakeEnv:
    name = "main"

    def __init__(self):
        self.repo = _Repo(config.env.repo)
        self.deployment = _Deployment()

    def communicate(self, input, timeout=25, *, check="ignore", error_msg="Command failed"):
        executed.append({"communicate": input, "timeout": timeout, "check": check})
        if input == "":
            return ""
        if input == "pwd":
            return SCENARIO.get("working_dir", "/app") + "\n"
        if input == "echo $PATH":
            return "/root/tools/review_on_submit_m/bin:/root/tools/edit_anthropic/bin:/root/tools/registry/bin:/usr/bin\n"
        if input.startswith(("export ", "cd ", "_state", "chmod")) or "&& source install.sh" in input or \
                "export ROOT=" in input:
            return ""
        o = outputs.pop(0)
        if o.get("timeout"):
            raise CommandTimeoutError("timeout")
        if o.get("syntax"):
            raise BashIncorrectSyntaxError(o["syntax"], extra_info={"bash_stdout": "", "bash_stderr": o["syntax"]})
        if "patch" in o:
            files["/root/model.patch"] = o["patch"]
        if "working_dir" in o:
            state["working_dir"] = o["working_dir"]
        return o["stdout"]

    def read_file(self, path, encoding=None, errors=None):
        executed.append({"read_file": str(path)})
        if str(path) == "/root/state.json":
            return json.dumps(state)
        if str(path) in files:
            return files[str(path)]
        if str(path).startswith("/app/"):
            return SCENARIO.get("files", {}).get(str(path), "")
        raise FileNotFoundError(path)

    def write_file(self, path, content):
        executed.append({"write_file": str(path), "content": content})

    def set_env_variables(self, env_variables):
        executed.append({"set_env": env_variables})

    def execute_command(self, command, shell=True, check=False, env=None, cwd=None):
        executed.append({"execute_command": command, "cwd": cwd})

    def interrupt_session(self):
        executed.append({"interrupt": True})


env = FakeEnv()
# RunSingle.run's own order: env.start (reset) is environment-only; the agent then runs.
err = None
try:
    result = agent.run(env=env, problem_statement=config.problem_statement, output_dir=SCRATCH / "out" / "inst")
    info = result.info
except BaseException as e:  # noqa: BLE001
    import traceback
    err = traceback.format_exc()
    info = {}
(OUT / "requests.json").write_text(json.dumps(seen, indent=1, ensure_ascii=False))
for i, r in enumerate(seen, 1):
    (OUT / f"req{i}.bin").write_bytes(r["body"].encode("utf-8"))
with (OUT / "recording.jsonl").open("w") as f:
    for r in recording:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
(OUT / "meta.json").write_text(json.dumps({
    "error": err, "exit_status": info.get("exit_status"), "submission": info.get("submission"),
    "waits": waits, "executed": executed, "tools": agent.tools.config.tools,
    "history": agent.history, "sweagent_version": sweagent.__version__,
}, indent=1, ensure_ascii=False, default=str))
print("requests:", len(seen), "exit:", info.get("exit_status"), "error:", (err or "")[-600:])
