"""Mouseion's Harbor 0.27.0 wrapper for little-coder 1.20.0 (decision 35, specialized round 2).

little-coder ships its own Terminal-Bench 2.0 adapter, `benchmarks/harbor_adapter/little_coder_agent.py`
(`LittleCoderAgent`, a plain `BaseAgent`): it starts `pi --mode rpc` with little-coder's extensions on the machine that
runs Harbor (`benchmarks/rpc_client.py`, `PiRpc`) and answers the ShellSession tool's requests by running each command
in the task container (`environment.exec`). This wrapper runs that adapter unchanged except for what follows.

Changes against the adapter, and why:
1. **pi runs in a container** (the controller image, `Dockerfile`), not on the PC: `PiRpc`'s `subprocess.Popen` of
   `node_modules/.bin/pi` becomes `docker run -i --init` of the same command line in the image, the repository's paths
   mapped to `/opt/little-coder`, the working directory `/work` (the adapter uses Harbor's own cwd). little-coder's
   extensions read files where pi runs: `project-context` looks for AGENTS.md/CLAUDE.md from the cwd upwards, the write
   guard asks `existsSync` of every path a shell command writes to. In the image those answers are fixed and known
   (`/opt/fs-list.txt`, plus `docker diff` after the run); on the PC they would depend on whatever lies there.
2. **The model's endpoint:** little-coder's own settings, per trial: `LLAMACPP_BASE_URL` =
   `http://<proxy>/r/<trial>/v1` (the proxy URL from `--ak proxy_url=…`, `__TRIAL__` replaced), `LLAMACPP_API_KEY` = the
   proxy key, `LITTLE_CODER_MODELS_FILE` = the image's `models.json` (the model `z-ai/glm-5.3-flash` under little-coder's
   provider `llamacpp`). Harbor's `-m llamacpp/z-ai/glm-5.3-flash` reaches the adapter as before.
3. **`LITTLE_CODER_PERMISSION_MODE=accept-all`.** The adapter sets no permission mode, so 1.20.0's shell whitelist
   (permission-gate, `auto`) refuses most commands in ShellSession (`sed -i`, redirects, `rm`, `make`, `pip`, …): the
   only tool there is. little-coder's README says the benchmark runner sets accept-all, and its Aider Polyglot and
   GAIA runners do (`benchmarks/aider_polyglot.py`, `benchmarks/gaia.py`); the Harbor adapter was not updated when the
   gate began to cover ShellSession. The write guard still runs (it is not part of the permission gate).
4. **The run's end:** the adapter closes pi's stdin after the first `agent_end`, waits 3 s and kills pi. Killing the
   `docker run` client doesn't stop a container, so after the adapter returns the container is killed (`docker kill`),
   a few milliseconds later than pi would have been.
5. **World log (decision 32):** every `environment.exec` the adapter's shell proxy makes is logged raw (command,
   timeout, stdout, stderr, return code, or the exception) to `agent/world.jsonl`, before the adapter's own formatting
   (`_format_output`: dedup, truncation, footer), which is harness code the copy rebuilds; plus the session id the
   ShellSessionReset text names, pi's argument list and environment (the key left out). After the run:
   `agent/fs-diff.txt` (`docker diff` of the controller container); pi's stderr is in the adapter's own
   `agent/little_coder.log`.
The adapter's prompt, tool list (ShellSession, ShellSessionCwd, ShellSessionReset), benchmark profile
(`terminal_bench`), turn cap (40), TB mode and timeouts are unchanged; pi's thinking level is pi's default (the adapter
sets none).
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import os
import subprocess
import sys
import time
from pathlib import Path

LC_SRC = Path(os.environ.get("MOUSEION_LC_SRC", str(Path.home() / "mouseion" / "little-coder" / "src")))
sys.path.insert(0, str(LC_SRC))

from benchmarks.harbor_adapter.little_coder_agent import LittleCoderAgent  # noqa: E402
import rpc_client  # noqa: E402  (the adapter put benchmarks/ on sys.path)

IMAGE = os.environ.get("MOUSEION_LC_IMAGE", "mouseion/little-coder:1.20.0-rec1")
IN_IMAGE = "/opt/little-coder"
MODELS_FILE = "/opt/lc-config/models.json"
PLACEHOLDER = "__TRIAL__"
# The environment pi sees: what PiRpc sets plus little-coder's provider settings. Nothing else of the PC's.
PASS = ("LITTLE_CODER_BENCHMARK", "LITTLE_CODER_ALLOWED_TOOLS", "LITTLE_CODER_SESSION_ID", "LITTLE_CODER_TB_MODE",
        "LITTLE_CODER_MAX_TURNS", "LLAMACPP_API_KEY", "OLLAMA_API_KEY", "LLAMACPP_BASE_URL", "LITTLE_CODER_MODELS_FILE",
        "LITTLE_CODER_PERMISSION_MODE")

_real_popen = subprocess.Popen
# The agent whose PiRpc is being built: PiRpc runs in asyncio.to_thread, which copies this context, so two trials
# running at once each start their own container.
_CURRENT: contextvars.ContextVar["MouseionLittleCoder"] = contextvars.ContextVar("mouseion_lc_agent")


class _SubprocessShim:
    """rpc_client's `subprocess`: its Popen of pi goes to the current agent's container (change 1)."""

    def __getattr__(self, name):
        return getattr(subprocess, name)

    @staticmethod
    def Popen(cmd, *a, **kw):  # noqa: N802
        agent = _CURRENT.get(None)
        if agent is not None and cmd and str(cmd[0]) == str(rpc_client.PI_BIN):
            return agent._popen(cmd, *a, **kw)
        return _real_popen(cmd, *a, **kw)


rpc_client.subprocess = _SubprocessShim()
rpc_client.PI_BIN = Path(__file__)  # PiRpc checks that pi exists; on the PC this file stands in, the image has pi


class _LoggedEnvironment:
    """The task environment, with each exec logged raw (change 5). Everything else is delegated."""

    def __init__(self, env, path: Path):
        self._env = env
        self._path = path

    def __getattr__(self, name):
        return getattr(self._env, name)

    async def exec(self, command: str, **kw):
        t0 = time.time()
        rec = {"t0": t0, "command": command, **{k: v for k, v in kw.items() if isinstance(v, (int, str, type(None)))}}
        try:
            res = await self._env.exec(command=command, **kw)
            rec.update(stdout=res.stdout, stderr=res.stderr, return_code=res.return_code)
            return res
        except BaseException as e:  # asyncio.TimeoutError and the rest: the adapter formats them
            rec.update(exception=type(e).__name__, message=str(e))
            raise
        finally:
            rec["t1"] = time.time()
            with self._path.open("a") as f:
                f.write(json.dumps(rec) + "\n")


class MouseionLittleCoder(LittleCoderAgent):
    def __init__(self, *args, proxy_url: str | None = None, **kwargs):
        self._proxy_url = proxy_url
        super().__init__(*args, **kwargs)

    def trial_name(self) -> str:
        return Path(self.logs_dir).parent.name

    def container_name(self) -> str:
        return f"mouseion-lc-{self.trial_name()}".replace("__", "-")

    def _popen(self, cmd, *a, **kw):
        """PiRpc's Popen of pi, as `docker run -i` of the same command line in the image (change 1)."""
        src = str(LC_SRC)
        inner = [IN_IMAGE + "/node_modules/.bin/pi"] + [c.replace(src, IN_IMAGE) if isinstance(c, str) else c for c in cmd[1:]]
        env = dict(kw.pop("env", None) or os.environ)
        env["LITTLE_CODER_PERMISSION_MODE"] = "accept-all"  # change 3
        env["LITTLE_CODER_MODELS_FILE"] = MODELS_FILE  # change 2
        env["LLAMACPP_BASE_URL"] = (self._proxy_url or "").replace(PLACEHOLDER, self.trial_name())
        env["LLAMACPP_API_KEY"] = os.environ["MOUSEION_PROXY_KEY"]
        with (Path(self.logs_dir) / "world.jsonl").open("a") as f:
            f.write(json.dumps({"session_id": env.get("LITTLE_CODER_SESSION_ID"), "pi_argv": inner,
                                "env": {k: env[k] for k in PASS if k in env and k != "LLAMACPP_API_KEY"}}) + "\n")
        kw.pop("cwd", None)
        docker = ["docker", "run", "-i", "--init", "--name", self.container_name(),
                  "--label", f"mouseion.trial={self.trial_name()}", "-w", "/work"]
        for k in PASS:
            if k in env:
                docker += ["-e", k]  # by name: values travel in the docker client's environment, never on a command line
        client_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp"),
                      **{k: env[k] for k in PASS if k in env}}
        return _real_popen(docker + [IMAGE] + inner, *a, env=client_env, **kw)

    async def run(self, instruction, environment, context) -> None:
        logs = Path(self.logs_dir)
        logs.mkdir(parents=True, exist_ok=True)
        _CURRENT.set(self)
        try:
            await super().run(instruction, _LoggedEnvironment(environment, logs / "world.jsonl"), context)
        finally:
            name = self.container_name()
            for cmd, out in ((["docker", "kill", name], None), (["docker", "diff", name], "fs-diff.txt"),
                             (["docker", "rm", "-f", name], None)):
                try:
                    r = await asyncio.to_thread(_real_popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).communicate)
                    if out:
                        (logs / out).write_text(r[0])
                except Exception:
                    pass
