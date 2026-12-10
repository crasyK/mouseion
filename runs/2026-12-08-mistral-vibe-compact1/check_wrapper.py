"""check_wrapper.py: run MouseionVibe (Harbor 0.27.0 + the wrapper) against a fake environment: nothing executed,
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
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
from harbor.agents.factory import AgentFactory  # noqa: E402
from harbor.models.trial.config import AgentConfig  # noqa: E402

TRIAL = "fix-git__AbCdEfG"
URL = f"http://192.0.2.1:8788/r/{TRIAL}/v1"
CONFIG = f"""active_model = "kit.glm-5.3-flash"
enable_telemetry = false
enable_update_checks = false
enable_auto_update = false
enable_notifications = false

[[providers]]
name = "runtime-openai"
api_base = "{URL}"
api_key_env_var = "MOUSEION_PROXY_KEY"
backend = "generic"
api_style = "openai"

[[models]]
name = "kit.glm-5.3-flash"
provider = "runtime-openai"
alias = "kit.glm-5.3-flash"
temperature = 0.2
thinking = "high"
"""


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
    cfg = AgentConfig(import_path="mouseion_mistral_vibe:MouseionVibe", model_name="openai/kit.glm-5.3-flash",
                      base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                      model_api_format="openai_chat_completions",
                      kwargs={"version": "3.1.5", "reasoning_effort": "high"})
    logs = OUT / TRIAL / "agent"
    logs.mkdir(parents=True, exist_ok=True)
    agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))
    env = FakeEnv()
    await agent.install(env)
    from harbor.models.agent.context import AgentContext
    try:
        await agent.run("Fix the repo. Don't 'break' it: $HOME {braces} ü\n", env, AgentContext())
    except Exception as e:  # noqa: BLE001
        env.calls.append({"run_error": repr(e)})
    text = json.dumps({"calls": env.calls}, indent=1, ensure_ascii=False)
    print(text.replace("sk-DUMMY-KEY", "<KEY>"))
    cmds = [c for c in env.calls if "command" in c]
    install = next((c for c in cmds if "uv tool install" in c["command"]), {"command": ""})
    conf = next((c for c in cmds if "VIBE_CONFIG_EOF" in c["command"]), {"command": ""})
    run = next((c for c in cmds if "vibe --auto-approve" in c["command"]), {"command": "", "env": {}})
    ok = {
        "install: uv tool install pinned to 3.1.5": "uv tool install --python 3.12 mistral-vibe==3.1.5 && vibe --version"
                                                     in install["command"],
        "config.toml: Harbor's, api_base with the trial id, temperature 0.2, thinking high":
            f"cat > /logs/agent/vibe-home/config.toml <<'VIBE_CONFIG_EOF'\n{CONFIG}\nVIBE_CONFIG_EOF" in conf["command"],
        "run: Harbor's command, the task shell-quoted":
            "vibe --auto-approve --trust --output text --prompt='Fix the repo. Don'\"'\"'t '\"'\"'break'\"'\"' it: "
            "$HOME {braces} ü\n' 2>&1 </dev/null | tee /logs/agent/vibe.txt" in run["command"],
        "run env: VIBE_HOME and the key's variable": (run.get("env") or {}).get("VIBE_HOME") == "/logs/agent/vibe-home"
                                                     and (run.get("env") or {}).get("MOUSEION_PROXY_KEY") == "sk-DUMMY-KEY",
        "no __TRIAL__ left anywhere": "__TRIAL__" not in text,
        "install record saved": any("install.txt" in c["command"] and "uv pip freeze" in c["command"] for c in cmds),
        "nothing after the run command but the install record": not any(c.get("run_error") for c in env.calls),
    }
    for k, v in ok.items():
        print(f"{'ok  ' if v else 'FAIL'} {k}", file=sys.stderr)
    sys.exit(0 if all(ok.values()) else 1)


asyncio.run(main())
