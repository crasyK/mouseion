"""The static check: the rebuild against AIDE ML 0.2.2's own bytes.

    .venv/bin/python harnesses/aide/0.2.2/checks/first_check.py <aide python> <scratch dir> <tasks dir>

<aide python> is a Python 3.10 with aideml 0.2.2 installed without dependencies and the builders' dependencies at
the release-date lock's versions (research/aide-versions/README.md, "The drivers"); <tasks dir> is
runs/2026-12-10-aide-rec1/make_tasks.py's output. Nothing leaves the machine and no script runs. Checks:
  1. node.yaml is what checks/build_yaml.py makes from AIDE's own prompt code now (byte for byte);
  2. the ports against AIDE's own functions (checks/world_check.py: data previews of the 11 tasks, 24 reply shapes,
     naturaldelta, trim, compile, time line, search policy and shuffle on 300 random trees);
  3. every scenario (checks/scenarios.py) run through AIDE's own loop (checks/aide_side.py) replays through run.py
     token- and wire-identical with every request byte-identical, with AIDE's Python (code and preview rebuilt) and
     without it (taken from the run);
  4. a one-byte change in a recorded request, in a recorded execution's output, and in a recorded random state is
     caught.
Prints one line per check and ALL OK, or what fails.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ENTRY = Path(__file__).resolve().parent.parent
ROOT = ENTRY.parents[2]
RUNDIR = ROOT / "runs" / "2026-12-10-aide-rec1"
AIDE_PY, SCRATCH, TASKS = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
VENV_PY = str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python")
fails: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


def sh(cmd: list[str], cwd: Path = SCRATCH) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)


SCRATCH.mkdir(parents=True, exist_ok=True)
# 1. the texts
with tempfile.TemporaryDirectory() as tmp:
    r = sh([AIDE_PY, "-I", str(ENTRY / "checks" / "build_yaml.py"), f"{tmp}/node.yaml"])
    ok("node.yaml = AIDE's prompt code with sentinels (build_yaml.py)",
       r.returncode == 0 and Path(f"{tmp}/node.yaml").read_bytes() == (ENTRY / "node.yaml").read_bytes(),
       r.stderr.strip()[-200:])

# 2. the ports
r = sh([AIDE_PY, "-I", str(ENTRY / "checks" / "world_check.py"), str(TASKS)])
lines = r.stdout.strip().splitlines()
ok(f"world_check.py ({sum(x.startswith('OK') for x in lines)} checks)", lines[-1:] == ["ALL OK"],
   "; ".join(x for x in lines if x.startswith("FAIL"))[:300])

# 3. the scenarios
scen, ref = SCRATCH / "scen", SCRATCH / "ref"
sh([sys.executable, "-I", str(ENTRY / "checks" / "scenarios.py"), str(scen)])
examples = Path(sh([AIDE_PY, "-I", "-c", "import aide, os; print(os.path.dirname(aide.__file__))"]).stdout.strip())
DATA = {"main": "bitcoin_price", "house": "house_prices", "crash": "bitcoin_price", "retry": "bitcoin_price"}
EXPECT = {"main": 15, "house": 2, "crash": 2, "retry": 5}


def replay(rec: Path, world: Path, side: bool, name: str) -> tuple[str, str]:
    args = [VENV_PY, str(ENTRY / "run.py"), "replay", str(rec), "--world", str(world)]
    if side:
        args += ["--aide-python", AIDE_PY, "--data", str(examples / "example_tasks" / DATA[name])]
    r = sh(args, cwd=ROOT)
    out = r.stdout + r.stderr
    tok = next((x for x in out.splitlines() if x.startswith(("TOKEN-", "NOT TOKEN"))), "no verdict")
    wir = next((x for x in out.splitlines() if x.startswith(("WIRE-", "NOT WIRE"))), "no verdict")
    return tok, wir


for name in EXPECT:
    r = sh([AIDE_PY, "-I", str(ENTRY / "checks" / "aide_side.py"), str(RUNDIR), str(SCRATCH / "work"),
            str(scen / f"{name}.json"), str(ref / name)])
    meta = json.loads((ref / name / "meta.json").read_text())
    ok(f"{name}: AIDE's own run ({EXPECT[name]} requests, {meta['executed']} executions, end: {meta['error']})",
       r.returncode == 0 and meta["answers_left"] == 0 and meta["outputs_left"] == 0 and not meta["socket_attempts"]
       and len(list((ref / name).glob("req*.bin"))) == EXPECT[name])
    for side in (True, False):
        tok, wir = replay(ref / name / "recording.jsonl", ref / name / "world.jsonl", side, name)
        n = EXPECT[name]
        ok(f"{name}: replay {'with AIDE' if side else 'without AIDE'}'s Python",
           tok == f"TOKEN-IDENTICAL ({n} of {n} chat requests also byte-identical)"
           and wir == f"WIRE-IDENTICAL ({n} requests)", f"{tok} | {wir}")

# 4. one-byte changes
main = ref / "main"
rec_lines = (main / "recording.jsonl").read_text().splitlines()
world_lines = (main / "world.jsonl").read_text().splitlines()
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    # a byte in request 8's text (an improve request: memory, previous code)
    e = json.loads(rec_lines[7])
    e["req_text"] = e["req_text"].replace("Kaggle grandmaster", "Kaggle grandmastes", 1)
    (t / "r.jsonl").write_text("\n".join(rec_lines[:7] + [json.dumps(e, ensure_ascii=False)] + rec_lines[8:]) + "\n")
    tok, wir = replay(t / "r.jsonl", main / "world.jsonl", True, "main")
    ok("a one-byte change in request 8 is caught", tok.startswith("NOT TOKEN") and wir.startswith("NOT WIRE"),
       f"{tok} | {wir}")
    # a byte in execution 1's output (it reaches review 1 and the memory of later drafts)
    out = []
    for x in world_lines:
        w = json.loads(x)
        if w["kind"] == "exec" and w["code"].find("0.0412") >= 0:
            w["term_out"][0] = w["term_out"][0].replace("0.0412", "0.0413")
        out.append(json.dumps(w, ensure_ascii=False))
    (t / "w1.jsonl").write_text("\n".join(out) + "\n")
    tok, wir = replay(main / "recording.jsonl", t / "w1.jsonl", True, "main")
    ok("a one-byte change in an execution's output is caught", tok.startswith("NOT TOKEN"), tok)
    # another random state before step 3, where AIDE debugged node 1 (a draw below debug_prob): one whose first
    # draw is above it, so the policy improves the best node instead
    import random
    seed = next(k for k in range(100) if random.Random(k).random() >= 0.5)
    out = []
    for x in world_lines:
        w = json.loads(x)
        if w["kind"] == "step" and w["node"] == 2:
            st = random.Random(seed).getstate()
            w["random_state"] = [st[0], list(st[1]), st[2]]
        out.append(json.dumps(w))
    (t / "w2.jsonl").write_text("\n".join(out) + "\n")
    tok, wir = replay(main / "recording.jsonl", t / "w2.jsonl", True, "main")
    ok("another random state before step 3 is caught", tok.startswith("NOT TOKEN"), tok)

print("ALL OK" if not fails else f"FAILED: {len(fails)}: {', '.join(fails)}")
sys.exit(1 if fails else 0)
