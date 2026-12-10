"""Capture the commands Harbor 0.27.0's adapter for <agent> runs, with a fake environment (nothing executed).
usage: python -I harbor_cmd.py <agent-name> <out.json> '<kwargs json>' ['<env json>']"""
import asyncio, json, os, socket, sys, logging
from pathlib import Path
socket.socket.connect = lambda self, addr: (_ for _ in ()).throw(OSError(f"blocked {addr}"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
NAME, OUT = sys.argv[1], Path(sys.argv[2])
kwargs = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
os.environ.update(json.loads(sys.argv[4]) if len(sys.argv) > 4 else {})
os.environ["MOUSEION_PROXY_KEY"] = "sk-DUMMY-KEY"
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
from harbor.agents.factory import AgentFactory
from harbor.models.trial.config import AgentConfig

class Res:
    def __init__(self, rc=0, out=""): self.return_code, self.stdout, self.stderr = rc, out, ""

class FakeEnv:
    default_user = None
    def __init__(self): self.calls = []
    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None, **kw):
        self.calls.append({"command": command, "env": env, "user": user, "cwd": cwd})
        return Res(0, "")
    async def upload_file(self, *a, **k): self.calls.append({"upload": [str(x) for x in a]})
    async def download_file(self, *a, **k): pass
    def __getattr__(self, n):
        async def f(*a, **k): self.calls.append({"other": n}); return Res()
        return f

async def main():
    cfg = AgentConfig(name=NAME, model_name="openai/kit.glm-5.3-flash",
                      base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                      model_api_format="openai_chat_completions", kwargs=kwargs)
    logs = OUT.parent / (OUT.stem + "-logs") / "fix-git__AbCdEfG" / "agent"; logs.mkdir(parents=True, exist_ok=True)
    agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))
    agent.session_id = "fix-git__AbCdEfG__agent"
    env = FakeEnv()
    err = None
    try:
        await agent.install(env)
        from harbor.models.agent.context import AgentContext
        await agent.run("Fix the repo. Don't 'break' it: $HOME {braces} ü", env, AgentContext())
    except Exception as e:
        err = repr(e)
    OUT.write_text(json.dumps({"error": err, "version_command": agent.get_version_command(), "calls": env.calls,
                      "connection_env_keys": sorted((agent.model_connection.env or {}).keys())}, indent=1, ensure_ascii=False))
asyncio.run(main())
