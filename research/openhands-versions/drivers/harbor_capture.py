"""Capture what Harbor 0.27.0's adapters execute (install + run), against a stand-in environment.

usage: <harbor venv>/bin/python -I harbor_capture.py <agent name> <outdir> [k=v agent kwargs...]
Nothing is executed; every exec is recorded and answered with rc 0 and empty output.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import netstub  # noqa: E402

name, out = sys.argv[1], Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
kw = {}
for a in sys.argv[3:]:
    k, v = a.split("=", 1)
    try:
        kw[k] = json.loads(v)
    except Exception:
        kw[k] = v

netstub.install(str(out), "no-model-host", lambda *a: (500, {}, b"", "x"))
os.environ["MOUSEION_PROXY_KEY"] = "sk-dummy-offline"

from harbor.agents.factory import AgentFactory  # noqa: E402
from harbor.environments.base import ExecResult  # noqa: E402
from harbor.models.trial.config import AgentConfig  # noqa: E402

calls = []


class StandIn:
    default_user = "agent"
    is_mounted = True

    def __getattr__(self, item):
        async def f(*a, **k):
            calls.append({"method": item, "args": [str(x) for x in a], "kwargs": {kk: str(vv) for kk, vv in k.items()}})
            return ExecResult(stdout="", stderr="", return_code=0)
        return f

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None, **k):
        calls.append({"method": "exec", "command": command, "cwd": cwd, "user": str(user), "env": env})
        return ExecResult(stdout="", stderr="", return_code=0)

    async def upload_file(self, source_path, target_path, **k):
        calls.append({"method": "upload_file", "source": str(source_path), "target": str(target_path),
                      "content": Path(source_path).read_text()[:400]})


cfg = AgentConfig(name=name, model_name="openai/kit.glm-5.3-flash",
                  base_url="http://192.0.2.1:8788/r/TRIAL/v1",
                  model_api_key_name="MOUSEION_PROXY_KEY", model_api_format="openai_chat_completions", kwargs=kw)
logs = out / "logs"
logs.mkdir(exist_ok=True)
agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs)


async def main():
    env = StandIn()
    await agent.setup(env) if hasattr(agent, "setup") else None
    try:
        await agent.install(env)
    except Exception as e:
        calls.append({"install_error": repr(e)})
    if hasattr(agent, "configure"):
        try:
            await agent.configure(env)
        except Exception as e:
            calls.append({"configure_error": repr(e)})
    from harbor.models.agent.context import AgentContext
    try:
        await agent.run("Fix the bug in /app/x.py. See https://example.com/spec for details.", env, AgentContext())
    except Exception as e:
        calls.append({"run_error": repr(e)})


asyncio.run(main())
txt = json.dumps(calls, indent=1).replace(os.environ["MOUSEION_PROXY_KEY"], "<KEY>")
(out / "calls.json").write_text(txt)
print(txt)
