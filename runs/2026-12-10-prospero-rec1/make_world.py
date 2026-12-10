#!/usr/bin/env python3
"""Each trial's world log from its saved Prospero state (agent/home.tgz):

    make_world.py <job dir> <recordings dir>   →   <recordings dir>/<trial>.world.jsonl

The format is harnesses/prospero/0.24.0/checks/to_world.py's (it does the work): the session directory, events.jsonl
and the shell's raw outputs. Run with python3 -I; the tars are read, never extracted.
"""
import subprocess
import sys
from pathlib import Path

TO_WORLD = Path(__file__).resolve().parents[2] / "harnesses/prospero/0.24.0/checks/to_world.py"
job, out = Path(sys.argv[1]), Path(sys.argv[2])
for tgz in sorted(job.glob("*/agent/home.tgz")):
    trial = tgz.parent.parent.name
    subprocess.run([sys.executable, "-I", str(TO_WORLD), str(tgz), str(out / f"{trial}.world.jsonl")], check=True)
    print(f"{trial}.world.jsonl")
