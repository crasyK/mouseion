"""The static check: the rebuild against AgentLab 0.4.2's own bytes.

    .venv/bin/python harnesses/agentlab/0.4.2/checks/first_check.py <agentlab python> <scratch dir>

<agentlab python> is a Python 3.12 with agentlab 0.4.2 and browsergym-miniwob 0.14.3 installed from the recording
image's lock (research/agentlab-versions/README.md, "The drivers"); it runs AgentLab's builders offline (HF_HUB_OFFLINE).
The side Python is run.py's own (data/side, checks/side-python.sh). Checks:
  1. step.yaml and the file's prompt are what checks/build_yaml.py makes from AgentLab's prompt code now, and the
     template filled by the copy equals MainPrompt for eight variants;
  2. side.py's parse and action names against AgentLab's (checks/parse_check.py: 28 replies, the action set) and
     the system prompt's token count run.py's budget assumes;
  3. the three scenarios run on the gaming PC (checks/pc/: AgentLab's own loop in the recording image, a real
     headless Chromium on miniwob.click-test, a scripted stub behind Mouseion's recorder; checks/pc_check.sh) replay
     token- and wire-identical with every request byte-identical, with the side Python (texts and parses rebuilt and
     checked against AgentLab's) and without it (taken from the world log);
  4. a one-byte change in a recorded request and in a recorded observation (the accessibility tree) is caught.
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
AL_PY, SCRATCH = sys.argv[1], Path(sys.argv[2]).resolve()
VENV_PY = str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python")
ENV = {**os.environ, "HF_HUB_OFFLINE": "1"}
fails: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


def sh(cmd: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False, env=env or ENV)


def replay(rec: Path, world: Path, side: bool) -> tuple[str, str]:
    env = {**ENV, "MOUSEION_AGENTLAB_PYTHON": "" if side else "/nonexistent"}
    cmd = [VENV_PY, str(ENTRY / "run.py"), "replay", str(rec), "--world", str(world)]
    if not side:   # no side Python: run.py's lookup finds none
        cmd = [VENV_PY, "-c", "import sys, runpy; sys.argv = sys.argv[1:]; sys.path.insert(0, sys.argv[0].rsplit('/', 1)[0]);"
               " import run; run.side_python = lambda o: None; sys.exit(run.main(sys.argv[1:]))",
               str(ENTRY / "run.py"), "replay", str(rec), "--world", str(world)]
    r = sh(cmd, env)
    out = r.stdout + r.stderr
    tok = next((x for x in out.splitlines() if x.startswith(("TOKEN-", "NOT TOKEN"))), "(no verdict)")
    wire = next((x for x in out.splitlines() if x.startswith(("WIRE-", "NOT WIRE"))), "(no verdict)")
    return tok, wire


SCRATCH.mkdir(parents=True, exist_ok=True)
# 1. the texts
r = sh([AL_PY, "-I", str(ENTRY / "checks" / "build_yaml.py"), str(SCRATCH / "step.yaml"), str(SCRATCH / "system.txt")])
prompt = sh([VENV_PY, "-c", "import yaml,sys; sys.stdout.write(yaml.safe_load(open(sys.argv[1]))['prompt'])",
             str(ENTRY / "harness.yaml")]).stdout
ok("step.yaml = AgentLab's MainPrompt with sentinels (build_yaml.py), 8 variants filled as MainPrompt",
   r.returncode == 0 and (SCRATCH / "step.yaml").read_bytes() == (ENTRY / "step.yaml").read_bytes()
   and '"variants": 8' in r.stdout, r.stderr.strip()[-300:])
ok("harness.yaml's prompt = dp.SystemPrompt", (SCRATCH / "system.txt").exists()
   and (SCRATCH / "system.txt").read_text("utf-8") == prompt)

# 2. the parse
r = sh([AL_PY, "-I", str(ENTRY / "checks" / "parse_check.py")])
lines = [x for x in r.stdout.splitlines() if x[:4] in ("OK  ", "FAIL", "ALL ")]
ok(f"parse_check.py ({sum(x.startswith('OK') for x in lines)} checks)", lines[-1:] == ["ALL OK"],
   "; ".join(x for x in lines if x.startswith("FAIL"))[:300])

# 3. the scenarios
for sc in sorted((ENTRY / "checks" / "pc").iterdir()):
    n = sum(1 for _ in open(sc / "recording.jsonl"))
    for side in (True, False):
        tok, wire = replay(sc / "recording.jsonl", sc / "world.jsonl", side)
        ok(f"scenario {sc.name} ({'side Python' if side else 'from the world log'}): {tok}; {wire}",
           tok.startswith("TOKEN-IDENTICAL (") and f"({n} of {n} " in tok and wire.startswith("WIRE-IDENTICAL"))

# 4. one-byte changes
sc = ENTRY / "checks" / "pc" / "main"
lines = (sc / "recording.jsonl").read_text("utf-8").splitlines()
e = json.loads(lines[0])
e["req_text"] = e["req_text"].replace("Click", "Clack", 1)
(SCRATCH / "byte-req.jsonl").write_text("\n".join([json.dumps(e, ensure_ascii=False), *lines[1:]]) + "\n", "utf-8")
tok, _ = replay(SCRATCH / "byte-req.jsonl", sc / "world.jsonl", True)
ok("a one-byte change in a recorded request is caught", tok.startswith("NOT TOKEN"), tok)
w = (sc / "world.jsonl").read_text("utf-8").splitlines()
k = next(i for i, x in enumerate(w) if json.loads(x)["kind"] == "obs")
o = json.loads(w[k])
node = next(n for n in o["axtree_object"]["nodes"] if n.get("name", {}).get("value"))
node["name"]["value"] = node["name"]["value"][:-1] + chr(ord(node["name"]["value"][-1]) ^ 1)
w[k] = json.dumps(o, ensure_ascii=False)
(SCRATCH / "byte-world.jsonl").write_text("\n".join(w) + "\n", "utf-8")
tok, _ = replay(sc / "recording.jsonl", SCRATCH / "byte-world.jsonl", True)
ok("a one-byte change in a recorded observation (the AXTree) is caught", tok.startswith("NOT TOKEN"), tok)

print("ALL OK" if not fails else f"{len(fails)} FAILED: " + "; ".join(fails))
sys.exit(0 if not fails else 1)
