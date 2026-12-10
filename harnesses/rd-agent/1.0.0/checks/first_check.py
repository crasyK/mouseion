"""The static check: the rebuild against R&D-Agent 1.0.0's own bytes.

    .venv/bin/python harnesses/rd-agent/1.0.0/checks/first_check.py <rd python> <tasks dir> <kernel venv> <scratch>

<rd python> is a Python 3.11 with runs/2026-12-10-rd-agent-rec1/requirements-lock-py311.txt installed (rdagent 1.0.0,
LiteLLM 1.102.1); <tasks dir> is make_tasks.py's output (iris is used); <kernel venv> a Python with
kenv-lock-py311.txt (pandas, scikit-learn, coverage; `strace` on PATH), where the scripted code runs. Nothing leaves
the machine: R&D-Agent's HTTP client is answered by checks/stub.py, other sockets are refused (checks/rd_side.py).
Checks:
  1. each scenario run through R&D-Agent's own loop (two loops on iris) replays through run.py token- and
     wire-identical with every request byte-identical, and R&D-Agent tried no socket: `main` (every call answered
     well) and `trouble` (an HTTP 500, a non-JSON reply and the JSON hint, a validation failure, a reply cut at the
     length limit, failing code and CoSTEER's next step, an evaluator reply without a field);
  2. prompts.yaml is what checks/build_yaml.py makes from R&D-Agent's files (byte for byte);
  3. a one-byte change is caught: in a recorded request, in a run's stdout in the world log, in a scores.csv reading,
     and in a recorded reply (the next request carries it).
Prints one line per check and ALL OK, or what fails.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ENTRY = Path(__file__).resolve().parent.parent
ROOT = ENTRY.parents[2]
PY, TASKS, KENV, SCRATCH = sys.argv[1], sys.argv[2], sys.argv[3], Path(sys.argv[4]).resolve()
VENV_PY = str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python")
LAUNCHER = str(ROOT / "runs" / "2026-12-10-rd-agent-rec1" / "mouseion_rd-agent.py")
fails: list[str] = []


def check(ok: bool, what: str) -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {what}")
    if not ok:
        fails.append(what)


def replay(rec: Path, world: Path) -> tuple[bool, str]:
    p = subprocess.run([VENV_PY, str(ENTRY / "run.py"), "replay", str(rec), "--world", str(world)],
                       capture_output=True, text=True)
    out = p.stdout + p.stderr
    tok = next((ln for ln in out.splitlines() if "TOKEN-IDENTICAL" in ln), "")
    wire = next((ln for ln in out.splitlines() if "WIRE-IDENTICAL" in ln), "")
    n = sum(1 for _ in rec.open())
    good = (p.returncode == 0 and tok == f"TOKEN-IDENTICAL ({n} of {n} requests also byte-identical)"
            and wire == f"WIRE-IDENTICAL ({n} requests)")
    return good, f"{tok} / {wire}"


def lines(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]


def write(p: Path, es: list[dict]) -> None:
    p.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in es), "utf-8")


def flip(s: str, needle: str) -> str:
    i = s.index(needle)
    c = s[i]
    return s[:i] + ("1" if c != "1" else "2") + s[i + 1:]


SCRATCH.mkdir(parents=True, exist_ok=True)
outs = {}
for sc in ("main", "trouble"):
    out = SCRATCH / f"rd-{sc}"
    p = subprocess.run([PY, "-I", str(ENTRY / "checks" / "rd_side.py"), LAUNCHER, TASKS, "iris", "2", sc, KENV,
                        str(out)], capture_output=True, text=True, cwd=SCRATCH)
    meta = json.loads((out / "meta.json").read_text()) if (out / "meta.json").exists() else {}
    check(p.returncode == 0 and meta.get("error") is None and not meta.get("socket_attempts"),
          f"{sc}: R&D-Agent ran {meta.get('requests')} requests offline (error {meta.get('error')}, socket attempts "
          f"{len(meta.get('socket_attempts') or [])})")
    good, verdicts = replay(out / "recording.jsonl", out / "mouseion-world.jsonl")
    check(good, f"{sc}: replay {verdicts}")
    outs[sc] = out

p = subprocess.run([PY, "-I", str(ENTRY / "checks" / "build_yaml.py"),
                    subprocess.run([PY, "-I", "-c", "import rdagent; print(rdagent.__path__[0])"], capture_output=True,
                                   text=True, cwd=SCRATCH).stdout.strip(), "--check"],
                   capture_output=True, text=True, cwd=SCRATCH)
check(p.returncode == 0, f"prompts.yaml is build_yaml.py's output byte for byte ({(p.stdout + p.stderr).strip()[-120:]})")

main = outs["main"]
rec, world = lines(main / "recording.jsonl"), lines(main / "mouseion-world.jsonl")
mut = SCRATCH / "mutations"
mut.mkdir(exist_ok=True)

r = json.loads(json.dumps(rec))
r[3]["req_text"] = flip(r[3]["req_text"], "Grandmaster")
write(mut / "req.jsonl", r)
good, v = replay(mut / "req.jsonl", main / "mouseion-world.jsonl")
check(not good and "NOT TOKEN-IDENTICAL" in v, f"one byte in request 4 is caught ({v})")

w = json.loads(json.dumps(world))
run_e = next(e for e in w if e["kind"] == "env_run" and "--debug" in e["entry_arg"] and "cv accuracy" in e["full_stdout"])
run_e["full_stdout"] = flip(run_e["full_stdout"], "cv accuracy 0.")
write(mut / "world-stdout.jsonl", w)
good, v = replay(main / "recording.jsonl", mut / "world-stdout.jsonl")
check(not good and "NOT TOKEN-IDENTICAL" in v, f"one byte in a run's stdout is caught ({v})")

w = json.loads(json.dumps(world))
sc_e = next(e for e in w if e["kind"] == "scores")
sc_e["str"] = sc_e["str"].replace("accuracy", "accuracz", 1)
sc_e["columns"] = ["accuracz"]
sc_e["columns_repr"] = sc_e["columns_repr"].replace("accuracy", "accuracz")
write(mut / "world-scores.jsonl", w)
good, v = replay(main / "recording.jsonl", mut / "world-scores.jsonl")
check(not good and "NOT TOKEN-IDENTICAL" in v, f"one byte in a scores.csv reading is caught ({v})")

r = json.loads(json.dumps(rec))
r[2]["resp_text"] = r[2]["resp_text"].replace("More trees help", "More trees hel1", 1)
write(mut / "reply.jsonl", r)
good, v = replay(mut / "reply.jsonl", main / "mouseion-world.jsonl")
check(not good and "NOT TOKEN-IDENTICAL" in v, f"one byte in reply 3 is caught in a later request ({v})")

print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
