"""check_wrapper.py: run MouseionCodex (Harbor 0.27.0 + the wrapper) against a fake environment: nothing executed, sockets blocked.
argv: OUTDIR CONFIG_JSON (PYTHONPATH=this folder; a Python with harbor==0.27.0). Prints every command and upload."""
import asyncio, json, os, socket, sys, logging
from pathlib import Path
socket.socket.connect = lambda self, addr: (_ for _ in ()).throw(OSError(f"blocked {addr}"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
cfg_json = json.loads(sys.argv[2])
os.environ["MOUSEION_PROXY_KEY"] = "sk-DUMMY-KEY"
from harbor.agents.factory import AgentFactory
from harbor.models.trial.config import AgentConfig

class Res:
    def __init__(self, rc=0, out=""): self.return_code, self.stdout, self.stderr = rc, out, ""

class FakeEnv:
    default_user = None
    def __init__(self): self.calls = []
    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None, **kw):
        self.calls.append({"command": command, "env": env, "user": user})
        return Res(0, "\nCODEX_RUNTIME_ID 1000 1000\n" if "CODEX_RUNTIME_ID" in command else "")
    async def upload_file(self, *a, **k):
        p = Path(a[0]) if a else None
        self.calls.append({"upload": [str(x) for x in a], "content": p.read_text() if p and p.exists() else None})
    async def download_file(self, *a, **k): pass
    def __getattr__(self, n):
        async def f(*a, **k): self.calls.append({"other": n, "args": [str(x)[:200] for x in a]}); return Res()
        return f

async def main():
    cfg = AgentConfig(import_path="mouseion_codex:MouseionCodex", model_name="openai/kit.glm-5.3-flash",
                      base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                      kwargs={"version": "0.162.1", "reasoning_effort": "high", "config": cfg_json})
    import harbor.models.trial.config as tc
    logs = OUT / "regex-log__AbCdEfG" / "agent"; logs.mkdir(parents=True, exist_ok=True)
    agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"),
                                                  base_url="http://192.0.2.1:8788/r/__TRIAL__/v1",
                                                  model_api_key_name="MOUSEION_PROXY_KEY") if False else None
    try:
        agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))
    except Exception as e:
        print("create failed:", repr(e)); raise
    env = FakeEnv()
    await agent.install(env)
    from harbor.models.agent.context import AgentContext
    try:
        await agent.run("Write a regex. Don't 'break' it: $HOME ü", env, AgentContext())
    except Exception as e:
        env.calls.append({"run_error": repr(e)})
    print(json.dumps({"calls": env.calls}, indent=1, ensure_ascii=False))
asyncio.run(main())
