# PRIVATE STUDY ONLY - never publish or quote these harnesses' prompts outside this local repo (proprietary harnesses).
"""Capture the commands Harbor 0.27.0's adapter for AGENT runs, with a fake environment (nothing executed).
argv: OUTDIR AGENT VERSION [json of extra kwargs] [json of AgentConfig overrides]"""
import asyncio, json, os, socket, sys, logging
from pathlib import Path
socket.socket.connect = lambda self, addr: (_ for _ in ()).throw(OSError(f"blocked {addr}"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
AGENT, VERSION = sys.argv[2], sys.argv[3]
extra_ak = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
over = json.loads(sys.argv[5]) if len(sys.argv) > 5 else {}
os.environ["MOUSEION_PROXY_KEY"] = "sk-DUMMY-KEY"
from harbor.agents.factory import AgentFactory
from harbor.models.trial.config import AgentConfig

class Res:
    def __init__(self, rc=0, out=""): self.return_code, self.stdout, self.stderr = rc, out, ""

class FakeEnv:
    default_user = None
    def __init__(self): self.calls = []
    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None, **kw):
        self.calls.append({"command": command, "env": env, "user": user, "cwd": cwd, "timeout_sec": timeout_sec})
        if "--version" in command: return Res(0, os.environ.get("FAKE_VERSION_OUT", ""))
        for sub, out in json.loads(os.environ.get("FAKE_OUT_RULES", "[]")):
            if sub in command: return Res(0, out)
        return Res(0, "")
    async def upload_file(self, *a, **k): self.calls.append({"upload": [str(x) for x in a]})
    async def download_file(self, *a, **k): pass
    def __getattr__(self, n):
        async def f(*a, **k): self.calls.append({"other": n}); return Res()
        return f

async def main():
    kwargs = {"version": VERSION, **extra_ak}
    base = dict(name=AGENT, model_name="openai/kit.glm-5.3-flash",
                base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                model_api_format="openai_chat_completions", kwargs=kwargs)
    base.update(over)
    base = {k: v for k, v in base.items() if v is not None}
    cfg = AgentConfig(**base)
    logs = OUT / "fix-git__AbCdEfG" / "agent"; logs.mkdir(parents=True, exist_ok=True)
    agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))
    agent.session_id = "fix-git__AbCdEfG__agent"
    env = FakeEnv()
    await agent.install(env)
    try: await agent.configure(env)
    except Exception as e: env.calls.append({"configure_error": repr(e)})
    from harbor.models.agent.context import AgentContext
    await agent.run("Fix the repo. Don't 'break' it: $HOME {braces} ü", env, AgentContext())
    print(json.dumps({"version_command": agent.get_version_command(), "calls": env.calls,
                      "connection_env_keys": sorted((agent.model_connection.env or {}).keys())}, indent=1))
asyncio.run(main())
