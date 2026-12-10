"""Offline check of mouseion_minimax_code.py in a Harbor 0.27.0 venv (no container, no network): Harbor's AgentFactory
builds the wrapper from the run's options; a fake environment records the install, configure and run commands. Then the
configure step's printf, sed and the wrapper's config patch run for real in a scratch folder on a config.yaml laid out
as `mcode provider add` 0.7.10 writes it, and the result must be the YAML mcode reads (webSearch off, thinking levels,
data contribution off).

    <harbor-0.27.0 venv>/bin/python -I test_mouseion_minimax_code.py <this folder> <scratch dir>
"""
import asyncio, os, re, subprocess, sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
os.environ["MOUSEION_PROXY_KEY"] = "dummy-key-for-the-check-0123456789"
import yaml
from mouseion_minimax_code import MouseionMCode  # noqa: F401  (imported as Harbor imports it)

class FakeEnv:
    default_user = "agent"
    def __init__(self): self.calls = []
    async def exec(self, command, user=None, env=None, cwd=None, timeout_sec=None):
        self.calls.append({"command": command, "user": user, "env": env})
        return SimpleNamespace(return_code=0, stdout="0.7.10\n", stderr="")
    async def upload_file(self, local, remote): self.calls.append({"upload": remote})

scratch = Path(sys.argv[2]); logs = scratch / "fix-git__AbCdEf" / "agent"; logs.mkdir(parents=True, exist_ok=True)
from harbor.agents.factory import AgentFactory
from harbor.models.trial.config import AgentConfig
cfg = AgentConfig(name="mouseion_minimax_code:MouseionMCode", model_name="openai/kit.glm-5.3-flash",
                  base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                  model_api_format="openai_chat_completions", kwargs={"version": "0.7.10"})
agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs)
print("agent:", type(agent).__name__, agent.name(), "version", agent._version)
env = FakeEnv()
async def go():
    await agent.install(env)
    await agent.run("Fix the repo's 'git' state; don't lose work.", env, SimpleNamespace())
asyncio.run(go())
ok = True
def check(c):
    if not c: print("  a command check failed")
    return c
cmds = [c for c in env.calls if "command" in c]
for c in cmds:
    e = {k: ("<key>" if "KEY" in k else v) for k, v in (c["env"] or {}).items()}
    print("EXEC", c["user"], e, "\n   ", c["command"][-360:].replace("\n", "\\n"))
install = next(c["command"] for c in cmds if "npm pack" in c["command"])
ok &= check("nvm install 22.23.1 && nvm alias default 22.23.1" in install and "nvm install 22 &&" not in install)
ok &= check("sha256sum -c -" in install and "npm install -g --before=2026-11-26T17:00:00Z /tmp/minimax-ai-code-0.7.10.tgz" in install)
configure = next(c["command"] for c in cmds if "mcode provider add" in c["command"])
ok &= check("--base-url http://192.0.2.1:8788/r/fix-git__AbCdEf/v1" in configure and "awk -v model=kit.glm-5.3-flash" in configure)
run = next(c for c in cmds if "mcode exec" in c["command"])
ok &= check("; export MCODE_DISABLE_TELEMETRY=1 MCODE_DISABLE_EVAL_CAPTURE=1; . ~/.nvm/nvm.sh; mcode exec --model custom_provider:harbor-openai/kit.glm-5.3-flash --config /tmp/harbor-mcode/harbor-config.yaml --permission full --output-format stream-json " in run["command"])
ok &= check((run["env"] or {}).get("OPENAI_API_KEY") == os.environ["MOUSEION_PROXY_KEY"] and (run["env"] or {}).get("MINIMAX_DATA_DIR") == "/tmp/harbor-mcode")
save = next(c["command"] for c in cmds if "install.txt" in c["command"])
ok &= check("--exclude=/tmp/harbor-mcode/config.yaml --exclude=/tmp/harbor-mcode/harbor-config.yaml /tmp/harbor-mcode" in save)
print("commands as intended:", ok)

# the configure step from `grep -q '^defaultModel:'` on, for real, in a scratch data dir
data = scratch / "data"; data.mkdir(exist_ok=True)
(data / "config.yaml").write_text("""logLevel: info
defaultModel: custom_provider:harbor-openai/kit.glm-5.3-flash
dataContribution:
  enabled: true
memory:
  enabled: false
  v2_enabled: true
  v2:
    writeEnabled: false
    recallEnabled: false
skipWindowsHardSafetyChecks: false
skipParentDeathGuard: false
custom_provider:
  harbor-openai:
    name: Harbor OpenAI
    kind: custom
    enabled: true
    api: openai-completions
    options:
      apiKey: dummy
      baseURL: http://192.0.2.1:8788/r/fix-git__AbCdEf/v1
      authMode: api-key
    models:
      kit.glm-5.3-flash:
        reasoning: true
        thinking_config:
          mode: switchable
          default_value: "true"
""")
tail = configure[configure.index("grep -q '^defaultModel:'"):].replace("/tmp/harbor-mcode", str(data))
subprocess.run(["bash", "-c", "set -euo pipefail; " + tail], check=True)
y = yaml.safe_load((data / "harbor-config.yaml").read_text())
m = y["custom_provider"]["harbor-openai"]["models"]["kit.glm-5.3-flash"]
good = (y["agents"]["default"]["features"]["webSearch"] is False and m["thinking"] == {"effortOptions": ["low", "medium", "high"], "defaultEffort": "high"}
        and y["dataContribution"]["enabled"] is False and m["reasoning"] is True)
print("harbor-config.yaml after Harbor's step and the patch: webSearch false, thinking high, dataContribution false:", good)
lines = (data / "harbor-config.yaml").read_text().split("\n")
print("   ", " | ".join(l for l in lines if re.search(r"thinking:|effort|webSearch|agents:|enabled: false", l)))
# a layout the patch doesn't know fails the step
(data / "config.yaml").write_text((data / "config.yaml").read_text().replace("      kit.glm-5.3-flash:", "      other-model:"))
r = subprocess.run(["bash", "-c", "set -euo pipefail; " + tail], capture_output=True, text=True)
print("another layout fails the step:", r.returncode != 0, r.stderr.strip()[-80:])
sys.exit(0 if ok and good and r.returncode != 0 else 1)
