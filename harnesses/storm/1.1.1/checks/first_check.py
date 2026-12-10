"""The static check: the rebuild against STORM 1.1.1's own bytes.

    HF_HOME=<hf cache> .venv/bin/python harnesses/storm/1.1.1/checks/first_check.py <storm python> <vector store> <scratch>

<storm python> is a Python 3.11 with runs/2026-12-10-storm-rec1/requirements-lock-py311.txt installed; <hf cache> holds
BAAI/bge-m3 and sentence-transformers/paraphrase-MiniLM-L6-v2 (the Dockerfile's revisions); <vector store> is a
VectorRM store made by `mouseion_storm.py build-corpus` (any corpus: a few FreshWiki articles do). Nothing leaves the
machine: STORM talks only to a local stub (checks/storm_stub.py) through a test recorder, other sockets are blocked
(checks/storm_side.py). Checks:
  1. every scenario run through STORM's own pipeline replays through run.py token- and wire-identical with every
     request byte-identical: three personas over three turns; extensions (once, twice, a field "" after an extension);
     an HTTP 500 and a 429 resent by the SDK; resends used up in answer_question (STORM's sorry answer); a null reply
     in answer_question and in write_lead (the run raises); an outline without sections; three identical personas
     (identical requests: threads and STORM's cache); and STORM tried no socket but the stub's and Wikipedia's;
  2. signatures.yaml is what checks/build_yaml.py makes from STORM's classes (byte for byte);
  3. a one-byte change in a recorded request, in a search result and in a section's hash in the world log is caught
     (the sections' order itself reaches no request: post_processing renumbers the citations).
Prints one line per check and ALL OK, or what fails.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ENTRY = Path(__file__).resolve().parent.parent
ROOT = ENTRY.parents[2]
sys.path.insert(0, str(ENTRY / "checks"))
import run_scenario  # noqa: E402

PY, STORE, SCRATCH = sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve()
VENV_PY = str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python")
fails: list[str] = []

SCENARIOS = [  # name, seed, stub script, runner arguments
    ("main", 7, {"turns": 3}, {"max_conv_turn": 3, "max_perspective": 2}),
    ("extensions", 3, {"turns": 1, "incomplete": ["ask", "outline"], "incomplete_twice": ["persona"],
                       "incomplete_always": ["answer"]}, {"max_conv_turn": 2, "max_perspective": 1}),
    ("resend", 5, {"turns": 1, "error": {"answer": 500, "queries": 429}}, {"max_conv_turn": 2, "max_perspective": 1}),
    ("resends-used-up", 11, {"turns": 2, "error_always": {"answer": 502}}, {"max_conv_turn": 2, "max_perspective": 1}),
    ("null-answer", 13, {"turns": 1, "null": ["answer"]}, {"max_conv_turn": 2, "max_perspective": 1}),
    ("null-lead", 17, {"turns": 1, "null": ["lead"]}, {"max_conv_turn": 2, "max_perspective": 1}),
    ("empty-outline", 19, {"turns": 1, "empty_outline": True}, {"max_conv_turn": 2, "max_perspective": 1}),
    ("same-personas", 23, {"turns": 2, "same_personas": True}, {"max_conv_turn": 2, "max_perspective": 3}),
]


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


def replay(rec: Path, world: Path) -> tuple[str, str, str]:
    r = subprocess.run([VENV_PY, str(ENTRY / "run.py"), "replay", str(rec), "--world", str(world)], cwd=ROOT,
                       capture_output=True, text=True, check=False)
    out = (r.stdout + r.stderr).splitlines()
    tok = next((x for x in out if x.startswith(("TOKEN-", "NOT TOKEN"))), "no verdict")
    wir = next((x for x in out if x.startswith(("WIRE-", "NOT WIRE"))), "no verdict")
    return tok, wir, "\n".join(out)


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]


def wj(p: Path, rows: list[dict]) -> None:
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")


def main() -> int:
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    SCRATCH.mkdir(parents=True)
    for name, seed, script, args in SCENARIOS:
        r = run_scenario.run(PY, STORE, SCRATCH, name, "Luttra Woman", seed=seed, script=script, args=args)
        d = SCRATCH / name
        sockets = [s for s in r["meta"].get("socket_attempts", []) if "wikipedia" not in s]
        tok, wir, out = replay(d / "recording.jsonl", d / "mouseion-world.jsonl")
        (d / "report.txt").write_text(out)
        n = r["requests"]
        good = tok == f"TOKEN-IDENTICAL ({n} of {n} requests also byte-identical)" and wir.startswith("WIRE-IDENTICAL")
        end = next((e for e in jl(d / "mouseion-world.jsonl") if e["kind"] == "end"), {})
        how = f"{n} requests, STORM {'raised ' + end['error']['type'] if 'error' in end else 'ended'}"
        ok(f"scenario {name}", good and not sockets, f"{how}; {tok}; {wir}" + (f"; sockets {sockets}" if sockets else ""))

    # 2. signatures.yaml from STORM's own classes
    r = subprocess.run([PY, "-I", str(ENTRY / "checks" / "build_yaml.py")], capture_output=True, text=True, check=False)
    ok("signatures.yaml is build_yaml.py's output", r.returncode == 0
       and r.stdout == (ENTRY / "signatures.yaml").read_text("utf-8"), r.stderr[-300:] if r.returncode else "")

    # 3. one-byte changes are caught
    d = SCRATCH / "main"
    rec, world = jl(d / "recording.jsonl"), jl(d / "mouseion-world.jsonl")
    bad = SCRATCH / "bad"
    bad.mkdir()
    r2 = [dict(e) for e in rec]
    i = len(r2) // 2
    r2[i]["req_text"] = r2[i]["req_text"].replace("Topic", "Topik", 1) if "Topic" in r2[i]["req_text"] \
        else r2[i]["req_text"].replace("e", "E", 1)
    wj(bad / "rec.jsonl", r2)
    tok, wir, _ = replay(bad / "rec.jsonl", d / "mouseion-world.jsonl")
    ok("a one-byte change in a recorded request is caught", tok.startswith("NOT TOKEN"), tok)
    w2 = [dict(e) for e in world]
    j = next(k for k, e in enumerate(w2) if e["kind"] == "search" and e["results"])
    w2[j] = json.loads(json.dumps(w2[j]))
    c = w2[j]["results"][0]["content"]
    w2[j]["results"][0]["content"] = c[:10] + ("X" if c[10:11] != "X" else "Y") + c[11:]
    wj(bad / "world-search.jsonl", w2)
    tok, wir, _ = replay(d / "recording.jsonl", bad / "world-search.jsonl")
    ok("a one-byte change in a search result is caught", tok.startswith("NOT TOKEN"), tok)
    w3 = [dict(e) for e in world]
    k = next(k for k, e in enumerate(w3) if e["kind"] == "section")
    h = w3[k]["sha256"]
    w3[k] = {**w3[k], "sha256": ("1" if h[0] == "0" else "0") + h[1:]}
    wj(bad / "world-sections.jsonl", w3)
    tok, wir, _ = replay(d / "recording.jsonl", bad / "world-sections.jsonl")
    ok("a section the world log names wrongly is caught", tok.startswith("NOT TOKEN"), tok)
    print("ALL OK" if not fails else f"FAILED: {', '.join(fails)}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
