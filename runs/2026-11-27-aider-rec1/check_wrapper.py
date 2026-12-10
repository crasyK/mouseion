"""check_wrapper.py: run MouseionAider (Harbor 0.27.0 + the wrapper) against a fake environment: nothing executed,
sockets blocked. argv: OUTDIR (PYTHONPATH=this folder; a Python with harbor==0.27.0). Prints every command, then the
checks' verdicts (exit 1 if one fails)."""
import asyncio
import json
import logging
import os
import socket
import sys
from pathlib import Path

socket.socket.connect = lambda self, addr: (_ for _ in ()).throw(OSError(f"blocked {addr}"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
os.environ["MOUSEION_PROXY_KEY"] = "sk-DUMMY-KEY"
from harbor.agents.factory import AgentFactory  # noqa: E402
from harbor.models.trial.config import AgentConfig  # noqa: E402

TRIAL = "regex-log__AbCdEfG"
URL = f"http://192.0.2.1:8788/r/{TRIAL}/v1"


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


async def main():
    cfg = AgentConfig(import_path="mouseion_aider:MouseionAider", model_name="openai/kit.glm-5.3-flash",
                      base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                      model_api_format="openai_chat_completions", kwargs={"reasoning_effort": "high"})
    logs = OUT / TRIAL / "agent"
    logs.mkdir(parents=True, exist_ok=True)
    agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))
    env = FakeEnv()
    await agent.install(env)
    if hasattr(agent, "configure"):
        await agent.configure(env)
    from harbor.models.agent.context import AgentContext
    try:
        await agent.run("Write a regex. Don't 'break' it: $HOME ü\n", env, AgentContext())
    except Exception as e:  # noqa: BLE001
        env.calls.append({"run_error": repr(e)})
    text = json.dumps({"calls": env.calls}, indent=1, ensure_ascii=False)
    print(text.replace("sk-DUMMY-KEY", "<KEY>"))
    cmds = [c for c in env.calls if "command" in c]
    install = next((c for c in cmds if "install.sh" in c["command"]), {"command": ""})
    run = next((c for c in cmds if "aider --yes" in c["command"]), {"command": "", "env": {}})
    settings = json.loads((run.get("env") or {}).get("AIDER_API_KEY_SETTINGS", "[]") or "[]")
    ok = {
        "install: the same installer, pinned to 0.86.2, sha256 kept, refuses a changed script":
            "curl -LsSf https://aider.chat/install.sh -o /tmp/aider-install.sh" in install["command"]
            and "sed 's/aider-chat@latest/aider-chat==0.86.2/' /tmp/aider-install.sh | sh" in install["command"]
            and "grep -q 'aider-chat@latest'" in install["command"]
            and "curl -LsSf https://aider.chat/install.sh | sh" not in install["command"],
        "run: --no-analytics --no-check-model-accepts-settings after --yes, Harbor's flags kept":
            "aider --yes --no-analytics --no-check-model-accepts-settings "
            "--chat-history-file=/logs/agent/aider.chat.history.md --reasoning-effort high "
            "--model-settings-file=\"$settings_path\" --model=openai/kit.glm-5.3-flash " in run["command"],
        "run: the task shell-quoted, output teed": "--message='Write a regex. Don'\"'\"'t '\"'\"'break'\"'\"' it: $HOME ü\n' "
                                                    "2>&1 | stdbuf -oL tee /logs/agent/aider.txt" in run["command"],
        "run: git snapshot as Harbor": "git -c user.name=Agent -c user.email=agent@localhost commit -q --no-verify "
                                        "--allow-empty -m 'Task files before agent run'" in run["command"],
        "run env: base URL with the trial id in OPENAI_BASE_URL and the model settings":
            run["env"].get("OPENAI_BASE_URL") == URL
            and settings == [{"name": "aider/extra_params", "extra_params": {"api_key": "sk-DUMMY-KEY", "api_base": URL}}],
        "no __TRIAL__ left anywhere": "__TRIAL__" not in text,
        "install record and home saved": any("install.txt" in c["command"] and "home.tgz" in c["command"]
                                             and '"$HOME/.aider"' in c["command"] and "uv pip freeze" in c["command"]
                                             and "/tmp/aider-install.sha256" in c["command"] for c in cmds),
    }
    for k, v in ok.items():
        print(f"{'ok  ' if v else 'FAIL'} {k}", file=sys.stderr)
    sys.exit(0 if all(ok.values()) else 1)


asyncio.run(main())
