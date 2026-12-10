"""Offline check of mouseion_omp.py in a Harbor 0.27.0 venv (no container, no network): Harbor's AgentFactory builds the
wrapper from the run's options; a fake environment records the install, the uploaded models.yml and config.yml and
the run command.

    <harbor-0.27.0 venv>/bin/python -I test_mouseion_omp.py <this folder> <scratch dir>
"""
import asyncio, os, sys, yaml
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
os.environ["MOUSEION_PROXY_KEY"] = "dummy-key-for-the-check-0123456789"
from mouseion_omp import MouseionOmp

class FakeEnv:
    default_user = "agent"
    def __init__(self): self.calls, self.uploads = [], {}
    async def exec(self, command, user=None, env=None, cwd=None, timeout_sec=None):
        self.calls.append({"command": command, "user": user, "env": env})
        return SimpleNamespace(return_code=0, stdout="omp/19.2.1\n", stderr="")
    async def upload_file(self, local, remote): self.uploads[remote] = Path(local).read_text()

logs = Path(sys.argv[2]) / "fix-git__AbCdEf" / "agent"; logs.mkdir(parents=True, exist_ok=True)
from harbor.agents.factory import AgentFactory
from harbor.models.trial.config import AgentConfig
# as `harbor run -a mouseion_omp:MouseionOmp -m openai/kit.glm-5.3-flash --base-url … --api-key-name MOUSEION_PROXY_KEY
# --api-format openai_chat_completions --ak version=19.2.1` builds it
cfg = AgentConfig(name="mouseion_omp:MouseionOmp", model_name="openai/kit.glm-5.3-flash",
                  base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                  model_api_format="openai_chat_completions", kwargs={"version": "19.2.1"})
agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs)
print("agent:", type(agent).__name__, agent.name(), "version", agent._version)
env = FakeEnv()
async def go():
    await agent.install(env)
    await agent.run("--Fix the repo's 'git' state; don't lose work.\n", env, SimpleNamespace())
asyncio.run(go())
for c in env.calls:
    print("EXEC", c["user"], {k: ("<key>" if "KEY" in k else v) for k, v in (c["env"] or {}).items()}, "\n   ", c["command"][-520:])
here = Path(sys.argv[1])
want_models = here.joinpath("omp-models.yml").read_text().replace("__BASE_URL__", "http://192.0.2.1:8788/r/fix-git__AbCdEf/v1")
for r, t in env.uploads.items():
    print("UPLOAD", r)
    if r.endswith("models.yml"):
        y = yaml.safe_load(t)["providers"]["kit"]
        print("   ", y["baseUrl"], y["apiKey"], y["models"][0])
        print("    models.yml == template with the trial URL:", t == want_models)
    if r.endswith("config.yml"):
        print("    config.yml == template:", t == here.joinpath("omp-config.yml").read_text())
key_ok = any((c["env"] or {}).get("MOUSEION_PROXY_KEY") == os.environ["MOUSEION_PROXY_KEY"] for c in env.calls)
print("key passed in the run's environment:", key_ok)
print("key not in any command or upload:", all(os.environ["MOUSEION_PROXY_KEY"] not in c["command"] for c in env.calls)
      and all(os.environ["MOUSEION_PROXY_KEY"] not in t for t in env.uploads.values()))
for name in ("install.txt", "home.tgz"):
    print(f"{name} saved:", any(name in c["command"] for c in env.calls))
