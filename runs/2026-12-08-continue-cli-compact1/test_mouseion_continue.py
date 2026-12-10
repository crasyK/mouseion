"""Offline check of mouseion_continue.py in a Harbor 0.27.0 venv (no container, no network): Harbor's AgentFactory builds
the wrapper from the run's options; a fake environment records the install, the config command and the run command.
The install's package files decode to this folder's, the config command writes this folder's template with the
trial's URL (as checks/run_cn.sh writes it for the static check) and no key.

    <harbor-0.27.0 venv>/bin/python -I test_mouseion_continue.py <this folder> <scratch dir>
"""
import asyncio, base64, os, re, shlex, subprocess, sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
os.environ["MOUSEION_PROXY_KEY"] = "dummy-key-for-the-check-0123456789"
from mouseion_continue import MouseionContinue, cn_config

HERE = Path(sys.argv[1])

class FakeEnv:
    default_user = "agent"
    def __init__(self): self.calls = []
    async def exec(self, command, user=None, env=None, cwd=None, timeout_sec=None):
        self.calls.append({"command": command, "user": user, "env": env})
        return SimpleNamespace(return_code=0, stdout="1.5.47\n", stderr="")
    async def upload_file(self, local, remote): raise AssertionError("no uploads expected")

scratch = Path(sys.argv[2]); logs = scratch / "fix-git__AbCdEf" / "agent"; logs.mkdir(parents=True, exist_ok=True)
from harbor.agents.factory import AgentFactory
from harbor.models.trial.config import AgentConfig
cfg = AgentConfig(name="mouseion_continue:MouseionContinue", model_name="openai/kit.glm-5.3-flash",
                  base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                  model_api_format="openai_chat_completions", kwargs={"version": "1.5.47"})
agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs)
print("agent:", type(agent).__name__, agent.name(), "version", agent._version)
env = FakeEnv()
task = "Fix the repo's 'git' state; don't lose work: $HOME `x` ü"
async def go():
    await agent.install(env)
    await agent.run(task, env, SimpleNamespace())
asyncio.run(go())
for c in env.calls:
    print("EXEC", c["user"], {k: ("<key>" if "KEY" in k else v) for k, v in (c["env"] or {}).items()}, "\n   ", c["command"][-300:])
ok = True
inst = [c for c in env.calls if "npm ci" in c["command"]]
ok &= len(inst) == 1 and "nvm install 22.23.1" in inst[0]["command"] and "sha256sum -c" in inst[0]["command"]
blobs = re.findall(r"printf %s (\S+) \| base64 -d > (package(?:-lock)?\.json)", inst[0]["command"])
got = {name: base64.b64decode(b) for b, name in blobs}
ok &= got == {"package.json": (HERE / "cn-package.json").read_bytes(), "package-lock.json": (HERE / "cn-package-lock.json").read_bytes()}
print("  install writes this folder's package.json and lock:", got.keys() == {"package.json", "package-lock.json"})
conf = [c for c in env.calls if "config.yaml" in c["command"] and "printf %s" in c["command"] and "cn -p" not in c["command"]]
ok &= len(conf) == 1
# run the config command's printf in a scratch HOME (a harmless printf into a file) and read what it writes
home = scratch / "home"; home.mkdir(exist_ok=True)
subprocess.run(["bash", "-c", conf[0]["command"]], env={"HOME": str(home), "PATH": "/usr/bin:/bin"}, check=True)
written = (home / ".mouseion-cn" / "config.yaml").read_text()
want = cn_config("http://192.0.2.1:8788/r/fix-git__AbCdEf/v1", "kit.glm-5.3-flash")
ok &= written == want and "dummy-key" not in written
print("  config as the static check's run_cn.sh writes it, trial URL, no key:", written == want and "dummy-key" not in written)
run = [c for c in env.calls if "-p --auto --config" in c["command"]]
ok &= len(run) == 1 and run[0]["env"].get("MOUSEION_PROXY_KEY") == os.environ["MOUSEION_PROXY_KEY"] \
      and run[0]["env"].get("CONTINUE_CLI_ENABLE_TELEMETRY") == "0" and "</dev/null" in run[0]["command"] \
      and shlex.quote(task) in run[0]["command"] and "nvm use 22.23.1" in run[0]["command"]
ok &= any("home.tgz" in c["command"] and "$HOME/.continue" in c["command"] for c in env.calls)
ok &= any("install.txt" in c["command"] for c in env.calls)
print("WRAPPER OK" if ok else "WRAPPER FAILED")
sys.exit(0 if ok else 1)
