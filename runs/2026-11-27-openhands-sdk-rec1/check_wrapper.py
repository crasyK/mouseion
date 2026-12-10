"""check_wrapper.py: run MouseionOpenHandsSDK (Harbor 0.27.0 + the wrapper) against a fake environment: nothing executed,
sockets blocked. argv: OUTDIR [json of extra --ak kwargs] (PYTHONPATH=this folder; a Python with harbor==0.27.0).
Prints every command (with its environment, the key replaced) the wrapper makes, as JSON."""
import asyncio, json, logging, os, socket, sys
from pathlib import Path

socket.socket.connect = lambda self, addr: (_ for _ in ()).throw(OSError(f"blocked {addr}"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
# record-openhands-sdk.sh's --ak options, as Harbor's parse_kwargs reads them
kwargs = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {
    "version": "1.64.1", "reasoning_effort": "high", "config": {"capability_overrides": {"supports_reasoning_effort": True}}}
os.environ["MOUSEION_PROXY_KEY"] = "sk-DUMMY-KEY"
from harbor.agents.factory import AgentFactory  # noqa: E402
from harbor.models.agent.context import AgentContext  # noqa: E402
from harbor.models.trial.config import AgentConfig  # noqa: E402


class Res:
    def __init__(self, rc=0, out=""):
        self.return_code, self.stdout, self.stderr = rc, out, ""


class FakeEnv:
    default_user = None

    def __init__(self):
        self.calls = []

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None, **kw):
        self.calls.append({"command": command, "env": env, "user": user})
        if 'python -c "import openhands.sdk"' in command:
            return Res(1, "")  # not pre-installed: the adapter installs the SDK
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
    cfg = AgentConfig(import_path="mouseion_openhands_sdk:MouseionOpenHandsSDK", model_name="openai/kit.glm-5.3-flash",
                      base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                      model_api_format="openai_chat_completions", kwargs=kwargs)
    logs = OUT / "fix-git__AbCdEfG" / "agent"
    logs.mkdir(parents=True, exist_ok=True)
    try:
        agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))
    except Exception as e:
        print(json.dumps({"create_error": repr(e)}))
        return
    env = FakeEnv()
    try:
        await agent.install(env)
        await agent.configure(env)
        await agent.run("Fix the repo. Don't 'break' it: $HOME ü\n", env, AgentContext())
    except Exception as e:
        env.calls.append({"error": repr(e)})
    print(json.dumps({"calls": env.calls}, indent=1, ensure_ascii=False).replace("sk-DUMMY-KEY", "<KEY>"))


asyncio.run(main())
