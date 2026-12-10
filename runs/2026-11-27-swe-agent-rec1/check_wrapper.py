"""check_wrapper.py: run MouseionSweAgent (Harbor 0.27.0 + the wrapper) against a fake environment: nothing executed,
sockets blocked. argv: OUTDIR (PYTHONPATH=this folder; a Python with harbor==0.27.0). Prints every command, then the
checks' verdicts (exit 1 if one fails). Also builds the git prelude alone and runs it with bash on two scratch folders
(one without a repository, one with), the only commands this check executes."""
import asyncio
import json
import logging
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

socket.socket.connect = lambda self, addr: (_ for _ in ()).throw(OSError(f"blocked {addr}"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
os.environ["MOUSEION_PROXY_KEY"] = "sk-DUMMY-KEY"
from harbor.agents.factory import AgentFactory  # noqa: E402
from harbor.models.trial.config import AgentConfig  # noqa: E402

import mouseion_swe_agent as W  # noqa: E402

TRIAL = "fix-git__AbCdEfG"
URL = f"http://192.0.2.1:8788/r/{TRIAL}/v1"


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


def make(kwargs):
    cfg = AgentConfig(import_path="mouseion_swe_agent:MouseionSweAgent", model_name="openai/kit.glm-5.3-flash",
                      base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                      model_api_format="openai_chat_completions", kwargs=kwargs)
    logs = OUT / TRIAL / "agent"
    logs.mkdir(parents=True, exist_ok=True)
    return AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))


async def main():
    agent = make({"version": W.COMMIT, "reasoning_effort": "high", "per_instance_cost_limit": "0"})
    env = FakeEnv()
    await agent.install(env)
    from harbor.models.agent.context import AgentContext
    try:
        await agent.run("Fix the repo. Don't 'break' it: $HOME ü\n", env, AgentContext())
    except Exception as e:  # noqa: BLE001
        env.calls.append({"run_error": repr(e)})
    print(json.dumps({"calls": env.calls}, indent=1, ensure_ascii=False).replace("sk-DUMMY-KEY", "<KEY>"))
    cmds = [c for c in env.calls if "command" in c]
    install = next((c for c in cmds if "sweagent-repo" in c["command"] and "uv pip install" in c["command"]),
                   {"command": ""})
    run = next((c for c in cmds if "sweagent run" in c["command"]), {"command": "", "env": {}})
    rc = run["command"]
    try:
        make({"version": "1.1.0", "reasoning_effort": "high"})
        refused = False
    except ValueError:
        refused = True
    default_cost = "--agent.model.per_instance_cost_limit 0" in make(
        {"version": W.COMMIT, "reasoning_effort": "high"}).build_cli_flags()
    # the prelude, alone, on two scratch folders
    prelude_ok = True
    with tempfile.TemporaryDirectory(dir=OUT) as d:
        bare, repo, logs = Path(d, "bare"), Path(d, "repo"), Path(d, "logs")
        for p in (bare, repo, logs):
            p.mkdir()
        (bare / "a.txt").write_text("a\n")
        (repo / "b.txt").write_text("b\n")
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        (repo / "uncommitted.txt").write_text("u\n")
        script = W.GIT_PRELUDE.replace("/logs/agent/", f"{logs}/")
        for folder in (bare, repo):
            r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + script], cwd=folder, capture_output=True,
                               text=True, env={"PATH": "/usr/bin:/bin", "HOME": d})
            note = (logs / "mouseion-git.txt").read_text()
            print(f"prelude in {folder.name}: exit {r.returncode}: {note.strip()}")
            want = "git init + one commit" if folder is bare else "existing repository"
            prelude_ok &= r.returncode == 0 and note.startswith(want)
        log = subprocess.run(["git", "-C", str(bare), "log", "--format=%an %s", "--name-only"], capture_output=True,
                             text=True).stdout
        prelude_ok &= "mouseion base" in log and "a.txt" in log
        prelude_ok &= not subprocess.run(["git", "-C", str(repo), "log"], capture_output=True).returncode == 0
    ok = {
        "install: SWE-agent fetched at the pinned commit": f'revision={W.COMMIT}' in install["command"],
        "install: resolution frozen (--exclude-newer 2026-11-25T23:00:00Z)":
            "uv pip install --exclude-newer 2026-11-25T23:00:00Z /opt/sweagent-repo 'litellm[mcp]'" in install["command"],
        "install runs as root": install.get("user") == "root",
        "run: the proxy URL with the trial name": f"--agent.model.api_base={URL}" in rc
            and (run.get("env") or {}).get("OPENAI_BASE_URL") == URL,
        "run: key passed by variable, not in the command": '--agent.model.api_key="$SWE_AGENT_MODEL_API_KEY"' in rc
            and "sk-DUMMY-KEY" not in rc,
        "run: effort high in completion_kwargs, temperature 1, top_p null patched":
            '"reasoning_effort": "high"' in rc and "model['temperature'] = 1" in rc and "model['top_p'] = None" in rc,
        "run: per_instance_cost_limit 0": "--agent.model.per_instance_cost_limit 0 " in rc,
        "run: --env.repo.reset=False": "sweagent run --env.repo.reset=False --agent.model.name=" in rc,
        "run: git prelude before sweagent run, after the instruction file":
            rc.index("MOUSEION_REPO=") < rc.index("sweagent run") and rc.index("problem_statement.md") < rc.index("MOUSEION_REPO="),
        "run: repo_name as Harbor names it": '"--env.repo.repo_name=$(if [ -d /testbed ]; then echo /testbed; else pwd; fi)"' in rc,
        "another version is refused (1.1.0)": refused,
        "cost limit 0 set when --ak omits it": default_cost,
        "prelude: git init + commit only without a repository": prelude_ok,
        "after the run: install.txt and home.tgz": any("/logs/agent/install.txt" in c["command"]
                                                       and "/root/.swe-agent-env" in c["command"] for c in cmds),
    }
    for k, v in ok.items():
        print(("ok   " if v else "FAIL ") + k)
    sys.exit(0 if all(ok.values()) else 1)


asyncio.run(main())
