"""The static check: the rebuild against PR-Agent 0.51.0's own bytes.

    .venv/bin/python harnesses/pr-agent/0.51.0/checks/first_check.py <pr-agent venv python> <world dir> <scratch dir>

<pr-agent venv python> is a Python 3.12 with pr-agent==0.51.0 installed (research/pr-agent-versions/README.md);
<world dir> is runs/2026-12-10-pr-agent-rec1/world/ (make_world.py's bundles; tasks.json in it or beside it). Nothing leaves the
machine: PR-Agent talks only to a local stub, other sockets are blocked. Checks:
  1. every scenario (checks/scenarios.py: the 11 tasks with their commands, a 503 and an empty answer resent, a
     reply that isn't YAML) run through PR-Agent's own code replays through run.py token- and wire-identical with
     every request byte-identical, and PR-Agent tried no other socket;
  2. prompts.yaml is what checks/build_yaml.py makes from the template variables PR-Agent rendered in step 1, and
     languages.yaml what checks/build_languages.py makes from PR-Agent's settings (byte for byte);
  3. a one-byte change in a recorded request and in a recorded diff of the world log is caught.
Prints one line per check and ALL OK, or what fails.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ENTRY = Path(__file__).resolve().parent.parent
ROOT = ENTRY.parents[2]
PY, WORLD, SCRATCH = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
VENV_PY = str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python")
fails: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


def sh(cmd: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False, env=env)


def replay(rec: Path, world: Path) -> tuple[str, str]:
    r = sh([VENV_PY, str(ENTRY / "run.py"), "replay", str(rec), "--world", str(world)])
    out = (r.stdout + r.stderr).splitlines()
    tok = next((x for x in out if x.startswith(("TOKEN-", "NOT TOKEN"))), "no verdict")
    wir = next((x for x in out if x.startswith(("WIRE-", "NOT WIRE"))), "no verdict")
    return tok, wir


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]


def wjl(p: Path, rows: list[dict]) -> None:
    p.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), "utf-8")


SCRATCH.mkdir(parents=True, exist_ok=True)
ref, dump = SCRATCH / "ref", SCRATCH / "vars.jsonl"
# 1. the scenarios through PR-Agent's own code, then through the rebuild
r = sh([sys.executable, "-I", str(ENTRY / "checks" / "scenarios.py"), PY, str(WORLD), str(SCRATCH / "work"), str(ref)],
       env={**os.environ, "PRA_DUMP_VARS": "1"})
ok("scenarios captured from PR-Agent's own code", r.returncode == 0, r.stderr.strip()[-300:])
EXIT = {"badyaml": [1]}
for d in sorted(p for p in ref.iterdir() if p.is_dir()):
    metas = json.loads((d / "meta.json").read_text())
    sockets = sum(len(m.get("socket_attempts") or []) for m in metas)
    exits = [m.get("exit") for m in metas]
    want_exit = EXIT.get(d.name, [None] * len(metas))   # pr_agent.cli.run returns None on success
    tok, wir = replay(d / "recording.jsonl", d / "world.jsonl")
    n = sum(1 for x in jl(d / "recording.jsonl") if x.get("req_text"))
    ok(f"{d.name}: {tok}; {wir}",
       tok.startswith("TOKEN-IDENTICAL") and f"{n} of {n} chat requests also byte-identical" in tok
       and wir.startswith("WIRE-IDENTICAL") and sockets == 0 and exits == want_exit,
       f"sockets {sockets}, exits {exits}" if sockets or exits != want_exit else "")

# 2. the texts
dump.write_text("".join((d / "vars.jsonl").read_text("utf-8") for d in sorted(ref.iterdir())
                        if (d / "vars.jsonl").exists()), "utf-8")
r = sh([sys.executable, "-I", str(ENTRY / "checks" / "build_yaml.py"), str(dump), "describe", "review", "ask"])
ok("prompts.yaml = PR-Agent's rendered templates (build_yaml.py)",
   r.returncode == 0 and r.stdout.encode() == (ENTRY / "prompts.yaml").read_bytes(), r.stderr.strip()[-200:])
pkg = sh([PY, "-I", "-c", "import pr_agent, os; print(os.path.dirname(pr_agent.__file__))"]).stdout.strip()
r = sh([sys.executable, "-I", str(ENTRY / "checks" / "build_languages.py"), pkg])
ok("languages.yaml = PR-Agent's settings (build_languages.py)",
   r.returncode == 0 and r.stdout.encode() == (ENTRY / "languages.yaml").read_bytes(), r.stderr.strip()[-200:])

# 3. one-byte changes are caught
src = ref / "redis-py__3899"
rows = jl(src / "recording.jsonl")
i = next(k for k, x in enumerate(rows) if x.get("req_text"))
t = rows[i]["req_text"]
j = t.index("cluster")
rows[i]["req_text"] = t[:j] + "C" + t[j + 1:]
wjl(SCRATCH / "mut-rec.jsonl", rows)
tok, wir = replay(SCRATCH / "mut-rec.jsonl", src / "world.jsonl")
ok("a one-byte change in a recorded request is caught", tok.startswith("NOT TOKEN") and wir.startswith("NOT WIRE"),
   f"{tok}; {wir}")
w = jl(src / "world.jsonl")
e = next(x for x in w if x["kind"] == "diff")
d = e["items"][0]["diff"]
j = d["text"].index("\n+") + 2
d["text"] = d["text"][:j] + "X" + d["text"][j + 1:]
wjl(SCRATCH / "mut-world.jsonl", w)
tok, wir = replay(src / "recording.jsonl", SCRATCH / "mut-world.jsonl")
ok("a one-byte change in a recorded diff is caught", tok.startswith("NOT TOKEN"), tok)

print("ALL OK" if not fails else f"{len(fails)} FAILED: " + "; ".join(fails))
sys.exit(1 if fails else 0)
