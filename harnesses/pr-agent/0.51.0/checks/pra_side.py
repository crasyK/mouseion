"""Reference bytes from PR-Agent 0.51.0's own code, for the rebuild's checks. Nothing leaves the machine:

    <pr-agent venv>/bin/python -I checks/pra_side.py <repo> <base url> <out dir> <command> [args...]

Runs `pr-agent --pr_url=<target branch> <command> …` (pr_agent.cli.run) inside <repo> (a git checkout on the PR's
head branch) with the local git provider, every non-loopback socket connect refused (and counted), and the model
endpoint at <base url> (the test recorder in front of checks/pra_stub.py, both on 127.0.0.1). The settings are the
recording run's (the launcher's, runs/2026-12-10-pr-agent-rec1/mouseion_pra.py) plus [openai] api_base and key. Writes <out dir>/meta.json (versions, socket attempts, exit, error) and the run's world log (mouseion_world)
when $MOUSEION_WORLD_LOG is set.
"""
import json
import os
import socket
import sys
from pathlib import Path

REPO, BASE, OUT = Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3]).resolve()
CMD = sys.argv[4:]
OUT.mkdir(parents=True, exist_ok=True)
attempts = []
_orig_connect = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX or (isinstance(addr, tuple) and addr[0] in ("127.0.0.1", "::1", "localhost")):
        return _orig_connect(self, addr)
    attempts.append(repr(addr))
    raise OSError(f"network blocked: {addr!r}")


socket.socket.connect = _connect
_orig_cex = socket.socket.connect_ex
socket.socket.connect_ex = lambda self, addr: (_connect(self, addr), 0)[1]
os.chdir(REPO)
os.environ["OPENAI__API_BASE"] = BASE
os.environ["OPENAI__KEY"] = "mouseion-static-check-key-0123456789"
sys.path.insert(0, os.environ.get("PRA_RUNDIR", str(Path(__file__).resolve().parents[4] / "runs" / "2026-12-10-pr-agent-rec1")))
import mouseion_pra  # noqa: E402  (the recording run's launcher: settings, world log, then pr_agent.cli.run)

if os.environ.get("PRA_DUMP_VARS"):   # research aid: the template variables of every fitted prompt
    from pr_agent.algo import token_budget as _tb
    _fit = _tb.AttemptTokenBudget.fit_prompt_variable

    def _dump(self, variables, variable_name, optional_text, **kw):
        r = _fit(self, variables, variable_name, optional_text, **kw)
        with open(OUT / "vars.jsonl", "a") as f:
            f.write(json.dumps({"vars": {k: v for k, v in variables.items()}, "name": variable_name,
                                "text": optional_text, "system_t": self.token_handler.system,
                                "user_t": self.token_handler.user, "system": r.system_prompt,
                                "user": r.user_prompt}, default=repr, ensure_ascii=False) + "\n")
        return r
    _tb.AttemptTokenBudget.fit_prompt_variable = _dump

code, err = None, None
try:
    code = mouseion_pra.main(["--pr_url=" + os.environ.get("PRA_TARGET", "main"), *CMD])
except BaseException as e:  # noqa: BLE001
    err = f"{type(e).__name__}: {e}"
from importlib.metadata import version  # noqa: E402

(OUT / "meta.json").write_text(json.dumps({
    "versions": {p: version(p) for p in ("pr-agent", "litellm", "openai", "httpx", "aiohttp", "tiktoken", "jinja2")},
    "python": sys.version.split()[0], "socket_attempts": attempts, "exit": code, "error": err}, indent=1))
print(json.dumps({"exit": code, "error": err, "socket_attempts": len(attempts)}))
