#!/usr/bin/env python3
"""compact_wrapper_diff.py: prove that a compaction run's wrapper changes only its one setting.

Runs the Harbor wrapper of a run folder (as its record script names it: `-a`, `-m`, `--base-url`, `--api-format`,
`--ak`) against a fake environment, nothing executed and sockets blocked, and records every command, environment and
uploaded file it would send. Does that for the compact1 folder and for the rec1 folder it was copied from
(`based_on` in its manifest.json), then prints the unified diff. The diff must show the run's setting and nothing else
(plus the job name and task list, which live in the record script, not the wrapper).

    HARBOR_PY=<python with harbor==0.27.0> python3 tools/compact_wrapper_diff.py runs/2026-12-08-crush-compact1
    ... --all              # every runs/*-compact1 folder; exit 1 if any diff is empty or a run fails

Each side runs in its own subprocess (PYTHONPATH = that folder), since both folders hold modules of the same name.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRIAL = "fix-git__AbCdEfG"


def harbor_args(script: Path) -> dict:
    """The `harbor run` arguments of a record script, with its own variables expanded by bash (only plain
    assignments are evaluated; nothing else in the script runs)."""
    text = script.read_text()
    m = re.search(r'"\$HOME/\.local/bin/harbor" run \\\n(.*?)\n(?!\s)', text, re.S)
    if not m:
        raise SystemExit(f"{script}: no harbor run block")
    block = m.group(1)
    assigns = [l for l in text.splitlines()
               if re.match(r"^[A-Z_][A-Z0-9_]*=\S", l) and not l.rstrip().endswith("\\")
               and not any(x in l for x in ("$(", "$!", "harbor")) and not l.startswith(("JOB=", "TASKS="))]
    prog = "\n".join(["HOME=/home/x", "HERE=/here", *assigns, 'TASK_ARGS=(-i fix-git)',
                      'printf "%s\\0" ' + block.replace("\\\n", " ")])
    out = subprocess.run(["bash", "-c", prog], capture_output=True, check=True).stdout.decode()
    argv = out.split("\0")[:-1]
    res: dict = {"ak": {}}
    it = iter(argv)
    for a in it:
        if a in ("-a", "-m", "--base-url", "--api-key-name", "--api-format"):
            res[a.lstrip("-")] = next(it)
        elif a == "--ak":
            k, v = next(it).split("=", 1)
            try:
                res["ak"][k] = json.loads(v) if v[:1] in "{[" else v
            except json.JSONDecodeError:
                res["ak"][k] = v
    return res


DUMP = r'''
import asyncio, hashlib, json, logging, os, socket, sys
from pathlib import Path
socket.socket.connect = lambda self, addr: (_ for _ in ()).throw(OSError(f"blocked {addr}"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
os.environ["MOUSEION_PROXY_KEY"] = "sk-DUMMY-KEY"
os.environ["OPENAI_API_KEY"] = "sk-DUMMY-KEY"
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
os.environ["HARBOR_ALLOW_INSECURE_MODEL_BASE_URL"] = "true"  # as record-antigravity-cli.sh exports it
from harbor.agents.factory import AgentFactory
from harbor.models.trial.config import AgentConfig
from harbor.models.agent.context import AgentContext
spec, out = json.loads(sys.argv[1]), Path(sys.argv[2])

class Res:
    def __init__(self, rc=0, out=""):
        self.return_code, self.stdout, self.stderr = rc, out, ""

class FakeEnv:
    default_user = None
    is_mounted = True
    def __init__(self):
        self.calls = []
    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None, **kw):
        self.calls.append({"command": command, "env": env, "cwd": cwd, "user": str(user)})
        # a version probe gets the version asked for (Antigravity's adapter refuses an empty answer)
        if "CODEX_RUNTIME_ID" in command:  # Codex's adapter asks the agent's uid and gid
            return Res(0, "\nCODEX_RUNTIME_ID 1000 1000\n")
        return Res(0, str(spec["ak"].get("version", "")) if "--version" in command else "")
    async def upload_file(self, src, dst, *a, **k):
        p = Path(src)
        data = p.read_bytes() if p.is_file() else b""
        try:
            body = data.decode() if len(data) < 200_000 else None
        except UnicodeDecodeError:
            body = None
        self.calls.append({"upload": str(dst), "sha256": hashlib.sha256(data).hexdigest(),
                           **({"text": body} if body is not None else {})})
    async def upload_dir(self, src, dst, *a, **k):
        self.calls.append({"upload_dir": str(dst)})
    async def download_file(self, *a, **k):
        pass
    def __getattr__(self, n):
        async def f(*a, **k):
            self.calls.append({"other": n, "args": [str(x)[:200] for x in a]})
            return Res()
        return f

async def main():
    cfg = AgentConfig(import_path=spec["a"], model_name=spec["m"], base_url=spec.get("base-url"),
                      model_api_key_name=spec.get("api-key-name"), model_api_format=spec.get("api-format"),
                      kwargs=spec["ak"])
    logs = out / spec["trial"] / "agent"
    logs.mkdir(parents=True, exist_ok=True)
    agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))
    env = FakeEnv()
    await agent.install(env)
    try:
        await agent.run("Fix the repo.\n", env, AgentContext())
    except Exception as e:  # noqa: BLE001
        env.calls.append({"run_error": repr(e)})
    text = json.dumps(env.calls, indent=1, ensure_ascii=False, sort_keys=True)
    print(text.replace(str(out), "<OUT>"))

asyncio.run(main())
'''


def dump(folder: Path, py: str, scratch: Path) -> list[str]:
    script = next(folder.glob("record-*.sh"))
    spec = harbor_args(script)
    spec["trial"] = TRIAL
    scratch.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([py, "-c", DUMP, json.dumps(spec), str(scratch)], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(folder)}, cwd=scratch)
    if r.returncode:
        raise RuntimeError(f"{folder.name}: wrapper run failed\n{r.stderr[-3000:]}")
    # one line per command/env entry, so the diff points at the changed piece
    lines = [f"agent: {spec['a']}  model: {spec['m']}  api: {spec.get('api-format')}  base: {spec.get('base-url')}",
             f"ak: {json.dumps(spec['ak'], sort_keys=True)}"]
    for call in json.loads(r.stdout):
        for k in sorted(call):
            v = call[k]
            if isinstance(v, dict):
                lines += [f"{k}.{kk} = {vv}" for kk, vv in sorted(v.items())]
            else:
                lines += [f"{k}: {line}" for line in str(v).splitlines() or [""]]
        lines.append("----")
    return lines


def check(folder: Path, py: str) -> int:
    manifest = json.loads((folder / "manifest.json").read_text())
    base = ROOT / "runs" / manifest["based_on"]
    scratch = Path(os.environ.get("TMPDIR", "/tmp")) / "compact-wrapper-diff"
    a = dump(base, py, scratch / "a")
    b = dump(folder, py, scratch / "b")
    diff = list(difflib.unified_diff(a, b, base.name, folder.name, lineterm="", n=1))
    print(f"==== {folder.name} (vs {base.name}): {sum(1 for l in diff if l[:1] in '+-' and l[:3] not in ('+++', '---'))} "
          "changed lines")
    print("\n".join(diff) if diff else "(no difference: the setting is not in the wrapper's output)")
    return 0 if diff or manifest.get("setting_in") == "record script" else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="*", type=Path)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--python", default=os.environ.get("HARBOR_PY", sys.executable))
    args = ap.parse_args()
    folders = sorted((ROOT / "runs").glob("*-compact1")) if args.all else args.folders
    bad = 0
    for f in folders:
        try:
            bad += check(f.resolve(), args.python)
        except Exception as e:  # noqa: BLE001
            print(f"==== {f.name}: FAILED: {str(e)[-1500:]}")
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
