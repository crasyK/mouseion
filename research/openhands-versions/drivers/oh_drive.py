"""Drive Harbor 0.27.0's openhands_sdk_runner.py (OpenHands SDK 1.64.1) offline.

usage: <oh venv>/bin/python -I oh_drive.py <scenario.json> <outdir> <runner.py>
Every network connection is refused (netstub); model requests are answered from the scenario.
Tool calls in the scenario are mine (fixed, harmless commands in a scratch workspace).
"""
import json
import os
import runpy
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import netstub  # noqa: E402

scen = json.load(open(sys.argv[1]))
out = os.path.abspath(sys.argv[2])
runner = os.path.abspath(sys.argv[3])
if os.path.exists(out):
    shutil.rmtree(out)
os.makedirs(out)
home = os.path.join(out, "home")
app = os.path.join(out, "app")
logs = os.path.join(out, "logs")
for d in (home, app, logs):
    os.makedirs(d)
for rel, content in scen.get("files", {}).items():
    p = os.path.join(app, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(content)
for rel, content in scen.get("home_files", {}).items():
    p = os.path.join(home, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(content)
with open(os.path.join(out, "instruction.txt"), "w") as f:
    f.write(scen["task"])

MODEL_HOST = "192.0.2.1"
BASE = f"http://{MODEL_HOST}:8788/r/TRIAL/v1"
keep = {k: os.environ[k] for k in ("PATH", "LANG", "TERM") if k in os.environ}
os.environ.clear()
os.environ.update(keep)
os.environ.update({
    "HOME": home, "SHELL": "/bin/bash", "USER": "agent",
    # Harbor's openhands_sdk.py run():
    "LLM_API_KEY": "sk-dummy-offline", "LLM_BASE_URL": BASE, "LLM_MODEL": "openai/kit.glm-5.3-flash",
    "AGENT_LOGS_DIR": logs, "TRAJECTORY_PATH": os.path.join(logs, "trajectory.json"),
    "LOAD_SKILLS": "1",
    "SKILL_PATHS": ":".join(["~/.openhands-sdk/skills", "~/.claude/skills", "~/.codex/skills", "~/.agents/skills",
                             "~/.goose/skills", "~/.gemini/skills", "~/.factory/skills", "~/.opencode/skill"]),
    "LLM_CONFIG": json.dumps({"api_mode": "chat"}),
})
os.environ.update(scen.get("env", {}))
os.chdir(app)

queues = {k: list(v) for k, v in scen.get("replies", {}).items()}
seen = []


def classify(j):
    if not j:
        return "other"
    msgs = j.get("messages") or []
    sys0 = msgs[0].get("content") if msgs else ""
    if isinstance(sys0, list):
        sys0 = "".join(p.get("text", "") for p in sys0 if isinstance(p, dict))
    if isinstance(sys0, str) and sys0.startswith("You are maintaining a context-aware state summary"):
        return "condense"
    if j.get("tools"):
        return "main"
    return "other"


def responder(n, request, body):
    try:
        j = json.loads(body)
    except Exception:
        j = None
    kind = classify(j)
    seen.append(kind)
    q = queues.get(kind) or []
    if not q:
        # end: a finish call for the main loop, a short text otherwise
        reply = {"content": "ok"} if kind != "main" else {"content": None, "tool_calls": [
            {"id": f"call_end_{n}", "type": "function",
             "function": {"name": "finish", "arguments": json.dumps({"message": "done"})}}]}
    else:
        reply = json.loads(json.dumps(q.pop(0)).replace("{APP}", app))
    if reply.get("http_status"):
        return reply["http_status"], {"content-type": "application/json"}, json.dumps(reply.get("error", {})).encode(), kind
    model = (j or {}).get("model", "x")
    if j and j.get("stream"):
        chunks = []
        for i, tc in enumerate(reply.get("tool_calls") or []):
            chunks.append({"tool_calls": [{"index": i, "id": tc["id"], "type": "function",
                                           "function": {"name": tc["function"]["name"], "arguments": ""}}]})
            chunks.append({"tool_calls": [{"index": i, "function": {"arguments": tc["function"]["arguments"]}}]})
        r = dict(reply)
        r["tool_call_chunks"] = chunks
        r["finish_reason"] = reply.get("finish_reason") or ("tool_calls" if reply.get("tool_calls") else "stop")
        return 200, {"content-type": "text/event-stream"}, netstub.stream_reply(model, r, n), kind
    r = dict(reply)
    r["finish_reason"] = reply.get("finish_reason") or ("tool_calls" if reply.get("tool_calls") else "stop")
    return 200, {"content-type": "application/json"}, netstub.json_reply(model, r, n), kind


netstub.install(out, MODEL_HOST, responder)

if not scen.get("allow_tmux"):
    # a container without tmux (Harbor's openhands-sdk install adds none): the subprocess backend
    import openhands.tools.terminal.terminal.factory as _f
    _f._is_tmux_available = lambda: False
    import openhands.tools.terminal.impl as _i
    _i._is_tmux_available = lambda: False

if scen.get("condenser"):
    # NOT Harbor's runner as shipped: OpenHands's own default condenser class, small limits, to see its request
    import openhands.sdk as _sdk
    from openhands.sdk.context.condenser import LLMSummarizingCondenser
    _A = _sdk.Agent

    def _agent_with_condenser(**kw):
        c = scen["condenser"]
        kw["condenser"] = LLMSummarizingCondenser(llm=kw["llm"].model_copy(update={"usage_id": "condenser"}),
                                                  max_size=c["max_size"], keep_first=c["keep_first"])
        return _A(**kw)
    _sdk.Agent = _agent_with_condenser

sys.argv = [runner, f"--instruction-file={os.path.join(out, 'instruction.txt')}", f"--logs-dir={logs}",
            f"--trajectory-path={os.path.join(logs, 'trajectory.json')}"]
rc = None
try:
    runpy.run_path(runner, run_name="__main__")
except SystemExit as e:
    rc = f"SystemExit({e.code})"
except BaseException as e:  # noqa: BLE001
    rc = repr(e)
with open(os.path.join(out, "result.json"), "w") as f:
    json.dump({"rc": rc, "kinds": seen}, f, indent=1)
print("DRIVER-DONE", rc, seen, file=sys.stderr)
os._exit(0)
