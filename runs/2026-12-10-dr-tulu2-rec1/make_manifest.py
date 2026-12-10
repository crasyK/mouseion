#!/usr/bin/env python3
"""Write this run's manifest from the trials on the PC (tools/pilot-manifest.py's way, for one entry).

    python3 runs/2026-12-10-dr-tulu2-rec1/make_manifest.py [--fetch]

--fetch first copies the job folders (~/mouseion/drtulu/jobs/drtulu2-9ef5fd0{-smoke,-rec1}/) from the PC into
data/drtulu2-trials/ (gitignored: generate.py's output holds the decrypted questions) and each trial's world log
(world.jsonl: the launcher's lines, the uuid4 draws, the service's exchanges, by time) next to its recording as
recordings/openrouter/<trial>.world.jsonl. The copy then replays every recording once and the manifest gets that
verdict as the expectation (an honest record: a recording that isn't identical is listed with what it gave, and the
README says why). Trials without a recording are listed under "unrecorded" with their exit code.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PC = "user@192.0.2.3"
JOBS = ["drtulu2-9ef5fd0-smoke", "drtulu2-9ef5fd0-rec1"]
RUNNER = [".venv/bin/python", "harnesses/dr-tulu2/9ef5fd0/run.py", "replay"]
DATA = ROOT / "data" / "drtulu2-trials"


def fetch() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    for job in JOBS:
        subprocess.run(["rsync", "-a", f"{PC}:mouseion/drtulu/jobs/{job}", str(DATA)], check=True)
    for t in sorted(DATA.glob("*/*/trial.json")):
        w = t.parent / "world.jsonl"
        if w.exists():
            shutil.copyfile(w, ROOT / "recordings" / "openrouter" / f"{t.parent.name}.world.jsonl")


def verdicts(out: str) -> tuple[str, str]:
    tok = next((x.split(" (")[0].split(":")[0] for x in out.splitlines() if "TOKEN-IDENTICAL" in x), "?")
    wire = next((x.split(" (")[0].split(":")[0] for x in out.splitlines() if "WIRE-IDENTICAL" in x), "?")
    return tok, wire


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fetch", action="store_true")
    opt = ap.parse_args()
    if opt.fetch:
        fetch()
    recs, unrec = [], []
    for t in sorted(DATA.glob("*/*/trial.json"), key=lambda p: (p.parent.parent.name != JOBS[0], p.parent.name)):
        trial = json.loads(t.read_text())
        name = trial["id"]
        rec = ROOT / "recordings" / "openrouter" / f"{name}.jsonl"
        if not rec.exists():
            unrec.append({"trial": name, "exit": trial["exit"]})
            continue
        args = ["--world", f"recordings/openrouter/{name}.world.jsonl"]
        p = subprocess.run([*RUNNER, str(rec.relative_to(ROOT)), *args], cwd=ROOT, capture_output=True, text=True)
        tok, wire = verdicts(p.stdout)
        print(f"{name}: {tok} / {wire}")
        recs.append({"recording": f"openrouter/{name}", "args": args, "expect": tok, "expect_wire": wire})
    m = {"entry": "dr-tulu2/9ef5fd0", "runner": RUNNER,
         "note": "dr-tulu2/9ef5fd0 recording run 1 (specialized round 2, decision 35, recorded 2026-12-10 on the "
                 "gaming PC): smoke, then 10 BrowseComp-Plus questions; expectations are the first replay's verdicts "
                 "(README: The run).",
         "recordings": recs}
    if unrec:
        m["unrecorded"] = unrec
    (HERE / "manifest.json").write_text(json.dumps(m, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
