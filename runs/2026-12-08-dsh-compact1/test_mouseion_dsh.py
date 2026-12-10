"""Offline check of mouseion_dsh.py in a Harbor 0.27.0 venv (no container, no network): Harbor's AgentFactory builds the
wrapper from the run's options; a fake environment records the install, the uploaded patch and the run command.

    <harbor-0.27.0 venv>/bin/python -I test_mouseion_dsh.py <this folder> <scratch dir>
"""
import asyncio, os, sys, yaml
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
os.environ["MOUSEION_PROXY_KEY"] = "dummy-key-for-the-check-0123456789"
from mouseion_dsh import MouseionDsh

class FakeEnv:
    default_user = "agent"
    def __init__(self): self.calls, self.uploads = [], {}
    async def exec(self, command, user=None, env=None, cwd=None, timeout_sec=None):
        self.calls.append({"command": command, "user": user, "env": env})
        return SimpleNamespace(return_code=0, stdout="0.2.2-rc.1\n", stderr="")
    async def upload_file(self, local, remote): self.uploads[remote] = Path(local).read_text()

logs = Path(sys.argv[2]) / "fix-git__AbCdEf" / "agent"; logs.mkdir(parents=True, exist_ok=True)
from harbor.agents.factory import AgentFactory
from harbor.models.trial.config import AgentConfig
# as `harbor run -a mouseion_dsh:MouseionDsh -m openai/kit.glm-5.3-flash --base-url … --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
# --ak version=0.2.2-rc.1` builds it
cfg = AgentConfig(name="mouseion_dsh:MouseionDsh", model_name="openai/kit.glm-5.3-flash",
                  base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                  model_api_format="openai_chat_completions", kwargs={"version": "0.2.2-rc.1"})
agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs)
print("agent:", type(agent).__name__, agent.name(), "version", agent._version)
env = FakeEnv()
async def go():
    await agent.install(env)
    await agent.run("Fix the repo's 'git' state; don't lose work.", env, SimpleNamespace())
asyncio.run(go())
for c in env.calls:
    print("EXEC", c["user"], {k: ("<key>" if "KEY" in k else v) for k, v in (c["env"] or {}).items()}, "\n   ", c["command"][-420:])
for r, t in env.uploads.items():
    print("UPLOAD", r)
    patch = yaml.safe_load(t)
    print("   ", patch[0]["config"]["providers"]["mouseion"]["baseURL"], patch[0]["config"]["providers"]["mouseion"]["models"][0]["id"], patch[1]["config"])
    check = Path(sys.argv[1]).joinpath("dsh-patch.yml").read_text().replace("__BASE_URL__", "http://192.0.2.1:8788/r/fix-git__AbCdEf/v1")
    print("    patch == template with the trial URL:", t == check)
key_ok = any((c["env"] or {}).get("MOUSEION_PROXY_KEY") == os.environ["MOUSEION_PROXY_KEY"] for c in env.calls)
print("key passed in the run's environment:", key_ok)
