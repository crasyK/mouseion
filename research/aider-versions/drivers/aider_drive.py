"""Drive Aider 0.86.2's own main() offline with Harbor 0.27.0's argv.

usage: <aider venv>/bin/python -I aider_drive.py <scenario.json> <outdir>
Every network connection is refused (netstub); model requests are answered from the scenario.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import netstub  # noqa: E402

scen = json.load(open(sys.argv[1]))
out = os.path.abspath(sys.argv[2])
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

MODEL_HOST = "192.0.2.1"
BASE = f"http://{MODEL_HOST}:8788/r/TRIAL/v1"
os.environ.clear()
os.environ.update({
    "HOME": home, "PATH": "/usr/bin:/bin", "SHELL": "/bin/bash", "TERM": "dumb",
    "OPENAI_API_KEY": "sk-dummy-offline", "OPENAI_BASE_URL": BASE,
    "GIT_CONFIG_NOSYSTEM": "1",
})
os.environ.update(scen.get("env", {}))
os.chdir(app)
if scen.get("git_snapshot", True):
    # Harbor's _SNAPSHOT_UNTRACKED_WORKSPACE
    subprocess.run("git init -q && timeout 120 git add -A && git -c user.name=Agent -c user.email=agent@localhost "
                   "commit -q --no-verify --allow-empty -m 'Task files before agent run'", shell=True, check=True)

settings_path = os.path.join(out, "aider-model-settings.json")
with open(settings_path, "w") as f:
    f.write(json.dumps([{"name": "aider/extra_params",
                         "extra_params": {"api_key": "sk-dummy-offline", "api_base": BASE}}]))

argv = ["aider", "--yes", f"--chat-history-file={logs}/aider.chat.history.md"]
argv += scen.get("flags", [])
argv += [f"--model-settings-file={settings_path}", "--model=openai/kit.glm-5.3-flash",
         "--message=" + scen["task"]]
argv += scen.get("flags_after", [])
sys.argv = argv

queues = {k: list(v) for k, v in scen.get("replies", {}).items()}
seen = []


def classify(body):
    try:
        j = json.loads(body)
    except Exception:
        return "other", None
    if j.get("stream"):
        return "main", j
    msgs = j.get("messages") or []
    first = msgs[0].get("content", "") if msgs else ""
    if isinstance(first, str) and first.startswith("You are an expert software engineer that generates concise"):
        return "commit", j
    if isinstance(first, str) and first.startswith("*Briefly* summarize"):
        return "summary", j
    return "other", j


def responder(n, request, body):
    kind, j = classify(body)
    seen.append(kind)
    q = queues.get(kind) or []
    reply = q.pop(0) if q else {"content": "Done." if kind == "main" else "chore: update"}
    if isinstance(reply, dict) and reply.get("http_status"):
        return reply["http_status"], {"content-type": "application/json"}, json.dumps(reply.get("error", {})).encode(), kind
    model = (j or {}).get("model", "x")
    if j and j.get("stream"):
        return 200, {"content-type": "text/event-stream"}, netstub.stream_reply(model, reply, n), kind
    return 200, {"content-type": "application/json"}, netstub.json_reply(model, reply, n), kind


netstub.install(out, MODEL_HOST, responder)

from aider.main import main  # noqa: E402

if scen.get("patch_playwright"):
    import aider.commands as _c
    def _no_playwright(io):
        netstub._log("blocked.jsonl", {"kind": "install_playwright (stubbed: would pip install aider-chat[playwright] and run playwright install --with-deps chromium)"})
        return False
    _c.install_playwright = _no_playwright

rc = None
try:
    rc = main()
except SystemExit as e:
    rc = f"SystemExit({e.code})"
with open(os.path.join(out, "result.json"), "w") as f:
    json.dump({"rc": repr(rc), "kinds": seen, "argv": argv}, f, indent=1)
print("DRIVER-DONE", rc, seen, file=sys.stderr)
