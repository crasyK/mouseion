"""check_wrapper.py: run MouseionTraeAgent (Harbor 0.27.0 + the wrapper) against a fake environment: nothing executed,
sockets blocked. argv: OUTDIR (PYTHONPATH=this folder; a Python with harbor==0.27.0). Prints every command, then the
checks' verdicts (exit 1 if one fails). The only thing it executes is the install command's constraint heredoc, with
bash, into a scratch file."""
import asyncio
import json
import logging
import os
import socket
import subprocess
import sys
from pathlib import Path

socket.socket.connect = lambda self, addr: (_ for _ in ()).throw(OSError(f"blocked {addr}"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
os.environ["MOUSEION_PROXY_KEY"] = "sk-DUMMY-KEY"
from harbor.agents.factory import AgentFactory  # noqa: E402
from harbor.models.agent.context import AgentContext  # noqa: E402
from harbor.models.trial.config import AgentConfig  # noqa: E402

import mouseion_trae_agent as W  # noqa: E402

TRIAL = "fix-git__AbCdEfG"
URL = f"http://192.0.2.1:8788/r/{TRIAL}/v1"
CONFIG = f"""agents:
  trae_agent:
    enable_lakeview: false
    model: runtime_model
    max_steps: 200
    tools:
    - bash
    - str_replace_based_edit_tool
    - sequentialthinking
    - task_done
model_providers:
  openai:
    api_key: sk-DUMMY-KEY
    provider: openai
    base_url: {URL}
models:
  runtime_model:
    model_provider: openai
    model: kit.glm-5.3-flash
    max_tokens: 16384
    temperature: 0.7
    top_p: 0.95
    top_k: 20
    max_retries: 10
    parallel_tool_calls: true
"""
RUN = ('export PATH="$HOME/.local/bin:$PATH"; trae-cli run --config-file /logs/agent/trae_config.yaml --working-dir . '
       '--trajectory-file /logs/agent/trae-trajectory.json --patch-path /logs/agent/trae-agent.patch '
       "--console-type simple 'Fix the repo. Don'\"'\"'t '\"'\"'break'\"'\"' it: $HOME ü\n' 2>&1 | stdbuf -oL tee "
       "/logs/agent/trae-agent.txt")


class Res:
    def __init__(self, rc=0, out=""):
        self.return_code, self.stdout, self.stderr = rc, out, ""


class FakeEnv:
    default_user = None
    is_mounted = True

    def __init__(self):
        self.calls = []

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None, **kw):
        self.calls.append({"command": command, "env": env, "user": str(user)})
        return Res(0, "")

    async def upload_file(self, *a, **k):
        self.calls.append({"upload": [str(x) for x in a]})

    async def download_file(self, *a, **k):
        pass

    def __getattr__(self, n):
        async def f(*a, **k):
            self.calls.append({"other": n, "args": [str(x)[:200] for x in a]})
            return Res()
        return f


def make(kwargs):
    cfg = AgentConfig(import_path="mouseion_trae_agent:MouseionTraeAgent", model_name="openai/kit.glm-5.3-flash",
                      base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                      kwargs=kwargs)
    logs = OUT / TRIAL / "agent"
    logs.mkdir(parents=True, exist_ok=True)
    return AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))


async def main():
    agent = make({"version": W.COMMIT})
    env = FakeEnv()
    await agent.install(env)
    try:
        await agent.run("Fix the repo. Don't 'break' it: $HOME ü\n", env, AgentContext())
    except Exception as e:  # noqa: BLE001
        env.calls.append({"run_error": repr(e)})
    shown = json.dumps({"calls": env.calls}, indent=1, ensure_ascii=False).replace("sk-DUMMY-KEY", "<KEY>")
    print(shown.replace(W.CONSTRAINTS, "<CONSTRAINTS>"))
    cmds = [c for c in env.calls if "command" in c]
    install = next((c for c in cmds if "uv tool install" in c["command"]), {"command": ""})
    ic = install["command"]
    conf = next((c for c in cmds if "TRAE_CONFIG_EOF" in c["command"]), {"command": "", "env": {}})
    run = next((c for c in cmds if "trae-cli run" in c["command"]), {"command": "", "env": {}})
    record = next((c for c in cmds if "install.txt" in c["command"]), {"command": ""})
    # the heredoc that writes the constraints, run alone into a scratch file
    head = ic.split("\n" + "(set -o pipefail)", 1)[0] if "MOUSEION_CONSTRAINTS_EOF" in ic else ""
    head = head[:head.index("MOUSEION_CONSTRAINTS_EOF\n", head.index("<<")) + len("MOUSEION_CONSTRAINTS_EOF\n")] if head else ""
    target = OUT / "constraints-written.txt"
    r = subprocess.run(["bash", "-c", head.replace(W.CONSTRAINTS_PATH, str(target))], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin"})
    src = Path(__file__).resolve().parents[2] / "research" / "trae-agent-versions" / "drivers" / "constraints-uvlock.txt"
    try:
        make({"version": "main"})
        refused = False
    except ValueError:
        refused = True
    ok = {
        "install: the constraint file is written first (heredoc, run here: same bytes as research's file)":
            r.returncode == 0 and target.exists() and target.read_text() == src.read_text(),
        "install: uv tool install -c <constraints> at the pinned commit":
            f'uv tool install --python 3.12 -c {W.CONSTRAINTS_PATH} "trae-agent[test,evaluation] @ '
            f'git+https://github.com/bytedance/trae-agent.git@{W.COMMIT}" && ' in ic,
        "install: otherwise Harbor's command (uv bootstrap, trae-cli --help)":
            "curl -LsSf https://astral.sh/uv/install.sh | sh" in ic and ic.rstrip().endswith("trae-cli --help"),
        "config: Harbor's YAML with the trial's proxy URL, provider openai (Responses)": conf["command"].endswith(
            f"cat > /logs/agent/trae_config.yaml <<'TRAE_CONFIG_EOF'\n{CONFIG}TRAE_CONFIG_EOF"),
        "run: Harbor's trae-cli command, unchanged": run["command"].endswith(RUN),
        "run: key in OPENAI_API_KEY only (no OPENAI_BASE_URL to override the file)": run.get("env") == {
            "OPENAI_API_KEY": "sk-DUMMY-KEY"},
        "after: install record (freeze of the tool venv) and $HOME/.trae-agent saved":
            'uv pip freeze --python "$(uv tool dir)/trae-agent/bin/python"' in record["command"]
            and "tar -czf /logs/agent/home.tgz $HOME/.trae-agent" in record["command"],
        "another version is refused": refused,
        "no command carries __TRIAL__": not any("__TRIAL__" in c["command"] for c in cmds),
    }
    for k, v in ok.items():
        print(f"{'ok  ' if v else 'FAIL'} {k}")
    print(f"{sum(ok.values())} of {len(ok)} ok")
    return 0 if all(ok.values()) else 1


sys.exit(asyncio.run(main()))
