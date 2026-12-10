"""check_wrapper.py: run MouseionCodePuppy (Harbor 0.27.0 + the wrapper) against a fake environment: nothing executed,
sockets blocked. argv: OUTDIR (PYTHONPATH=this folder; a Python with harbor==0.27.0). Prints every command, then the
checks' verdicts (exit 1 if one fails)."""
import asyncio
import base64
import json
import logging
import os
import re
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

TRIAL = "fix-git__AbCdEfG"
URL = f"http://192.0.2.1:8788/r/{TRIAL}/v1"
HERE = Path(__file__).resolve().parent
MODELS = {"openai/kit.glm-5.3-flash": {"type": "custom_openai", "name": "kit.glm-5.3-flash",
                                        "custom_endpoint": {"url": URL, "api_key": "$CODE_PUPPY_API_KEY"}}}
CFG = ("[puppy]\npuppy_name = Puppy\nowner_name = User\nauto_save_session = false\n"
       "model_settings_openai_kit_glm_5_3_flash_reasoning_effort = high\n"
       "model_settings_openai_kit_glm_5_3_flash_glm_reasoning_effort = high\n")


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


def decoded(command: str, path: str) -> str | None:
    m = re.search(r"printf '%s' '?([A-Za-z0-9+/=]+)'? \| base64 -d > " + re.escape(path), command)
    return base64.b64decode(m.group(1)).decode() if m else None


async def main():
    cfg = AgentConfig(import_path="mouseion_code_puppy:MouseionCodePuppy", model_name="openai/kit.glm-5.3-flash",
                      base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                      model_api_format="openai_chat_completions",
                      kwargs={"version": "0.0.971", "reasoning_effort": "high"})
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
    setup = next((c for c in cmds if "extra_models.json" in c["command"]), {"command": "", "env": {}})
    run = next((c for c in cmds if "code-puppy --yolo" in c["command"]), {"command": "", "env": {}})
    pins = decoded(install["command"], "/tmp/mouseion-code-puppy-constraints.txt")
    models = decoded(setup["command"], "$HOME/.code_puppy/extra_models.json")
    puppy = decoded(setup["command"], "$HOME/.code_puppy/puppy.cfg")
    ok = {
        "install: uv 0.11.29, Python 3.13.14, the constraints, code-puppy 0.0.971":
            "curl -LsSf https://astral.sh/uv/0.11.29/install.sh | sh" in install["command"]
            and "uv tool install --python 3.13.14 --constraints /tmp/mouseion-code-puppy-constraints.txt "
                "code-puppy==0.0.971 && code-puppy --version" in install["command"],
        "install: the constraints are the frozen resolution's 122 other pins":
            pins == (HERE / "constraints-0.0.971.txt").read_text() and pins.count("\n") == 122
            and "code-puppy==" not in pins,
        "extra_models.json: custom_openai, the trial's URL, the key by reference":
            models is not None and json.loads(models) == MODELS,
        "puppy.cfg: Harbor's lines and the glm effort line": puppy == CFG,
        "run: Harbor's command, the task shell-quoted":
            ("code-puppy --yolo true --disable-ask-user-question --usage-file /logs/agent/code-puppy-usage.json "
             "--model openai/kit.glm-5.3-flash --prompt 'Fix the repo. Don'\"'\"'t '\"'\"'break'\"'\"' it: $HOME "
             "{braces} ü\n' 2>&1 </dev/null | stdbuf -oL tee /logs/agent/code-puppy.txt") in run["command"],
        "run env: the key as CODE_PUPPY_API_KEY": (run.get("env") or {}).get("CODE_PUPPY_API_KEY") == "sk-DUMMY-KEY",
        "no __TRIAL__ left anywhere": "__TRIAL__" not in text and "__TRIAL__" not in (models or ""),
        "install record and home saved": any("install.txt" in c["command"] and "uv pip freeze" in c["command"]
                                             and "home.tgz $HOME/.code_puppy" in c["command"] for c in cmds),
        "no error": not any(c.get("run_error") for c in env.calls),
    }
    for k, v in ok.items():
        print(f"{'ok  ' if v else 'FAIL'} {k}", file=sys.stderr)
    sys.exit(0 if all(ok.values()) else 1)


asyncio.run(main())
