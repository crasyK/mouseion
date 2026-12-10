#!/usr/bin/env python3
"""mouseion verify: replay every recording of every entry and print one table (plan-automation.md §3 step 1).

Reads `runs/*/manifest.json` and, when the private collection is checked out at `private/`, `private/runs/*/manifest.json`:

    {"entry": "pi/1.5.2", "runner": ["node", "--import", "tsx", "harnesses/pi/1.5.2/run.ts", "replay"],
     "recordings": [{"recording": "<name>", "args": [...], "expect": "TOKEN-IDENTICAL",
                     "expect_wire": "WIRE-IDENTICAL", "count_source": "C"}]}

and runs `<runner> <recordings>/<name>.jsonl <args>` from the root of the collection that holds the manifest (this
repo, or `private/`), against the Fausth submodule `fausth/` the runners import (Python: the venv's editable install;
TypeScript: `#fausth/*` in package.json; Rust: the Cargo path). A relative interpreter (`.venv/bin/python`) is taken
from this repo's root. Recordings come from `$MOUSEION_RECORDINGS` (default `recordings/` here, never in git); a
runner argument starting with `recordings/` is read from there too. A recording passes when its verdict lines equal
the expected ones (a run that was identical stays identical; a recording known to end early stays "as far as
recorded"). A compaction recording names where the copy's trigger count comes from (`count_source`, per recording
or for the whole manifest; decision 26 (4)): `C`, computed by the copy, or `R`, read from the recording, which
the table labels, as an R recording proves the trigger's decision only, not its count.
Exit 1 on any difference: run it before every Fausth tag and after every change to a runner.

    python3 tools/verify.py                 # everything
    python3 tools/verify.py --run hermes    # runs whose folder name contains "hermes"
    python3 tools/verify.py --report FILE   # also write the table as Markdown
    python3 tools/verify.py --public        # this repo's entries only, even with private/ checked out
"""
from __future__ import annotations

import argparse
import os
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT / "private"
RECORDINGS = Path(os.environ.get("MOUSEION_RECORDINGS") or ROOT / "recordings").resolve()
TOKEN = re.compile(r"^(NOT IDENTICAL|NOT TOKEN-IDENTICAL|TOKEN-IDENTICAL(?: AS FAR AS RECORDED)?)", re.M)
WIRE = re.compile(r"^(NOT WIRE-IDENTICAL|WIRE-IDENTICAL(?: AS FAR AS RECORDED)?)", re.M)
SAME = re.compile(r"\((\d+) of (\d+) (?:compared )?(?:chat )?requests also byte-identical")


def where(arg: str, cwd: Path) -> str:
    """A runner argument as the replay needs it: `recordings/…` from the recordings folder, and an interpreter path
    (`.venv/bin/python`) that a collection's root lacks from this repo's root."""
    if arg.startswith("recordings/"):
        return str(RECORDINGS / arg[len("recordings/"):])
    if arg.startswith(".venv/") and not (cwd / arg).exists():
        return str(ROOT / arg)
    return arg


def one(run: Path, entry: str, runner: list[str], item: dict, count: str = "") -> dict:
    rec = RECORDINGS / f"{item['recording']}.jsonl"
    cwd = run.parent.parent
    runner = [where(a, cwd) for a in runner]
    row = {"run": run.name, "private": cwd == PRIVATE, "entry": entry, "recording": item["recording"], "expect": item.get("expect", ""),
           "count": item.get("count_source", count),
           "expect_wire": item.get("expect_wire", ""), "token": "", "wire": "", "bytes": "", "first": "", "ok": False}
    if not rec.exists():
        row["token"] = "recording missing"
        return row
    try:
        res = subprocess.run([*runner, str(rec), *[where(a, cwd) for a in item.get("args", [])]], cwd=cwd, capture_output=True, text=True,
                             timeout=1800)
        out = res.stdout + res.stderr
    except subprocess.TimeoutExpired:
        out = "timeout"
    m = TOKEN.search(out)
    row["token"] = m.group(1) if m else "no verdict"
    w = WIRE.search(out)
    row["wire"] = w.group(1) if w else ""
    s = SAME.search(out)
    row["bytes"] = f"{s.group(1)}/{s.group(2)}" if s else ""
    if not (m and m.group(1) == row["expect"]) or (row["expect_wire"] and row["wire"] != row["expect_wire"]):
        diff = re.search(r"^(?:  >.*|.*differences?.*|.*first difference.*)$", out, re.M)
        row["first"] = (diff.group(0).strip() if diff else out.strip().splitlines()[-1] if out.strip() else "")[:160]
    row["ok"] = row["token"] == row["expect"] and (not row["expect_wire"] or row["wire"] == row["expect_wire"])
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", default="", help="only runs whose folder name contains this")
    ap.add_argument("--report", help="also write the table as Markdown to this file")
    ap.add_argument("-j", type=int, default=4, help="replays at once")
    ap.add_argument("--public", action="store_true", help="leave out private/ even when it is checked out")
    opt = ap.parse_args()
    jobs = []
    manifests = sorted(ROOT.glob("runs/*/manifest.json"))
    if PRIVATE.is_dir() and not opt.public:
        manifests += sorted(PRIVATE.glob("runs/*/manifest.json"))
    for mf in manifests:
        if opt.run not in mf.parent.name:
            continue
        m = json.loads(mf.read_text())
        jobs += [(mf.parent, m["entry"], m["runner"], item, m.get("count_source", "")) for item in m["recordings"]]
    with ThreadPoolExecutor(opt.j) as pool:
        rows = list(pool.map(lambda j: one(*j), jobs))
    lines = ["| Run | Entry | Recording | Tokens | Same bytes | Wire | Count | OK |", "|---|---|---|---|---|---|---|---|"]
    label = {"C": "computed", "R": "R: read from the recording"}
    for r in rows:
        lines.append(f"| {r['run']} | {r['entry']} | {r['recording']} | {r['token']} | {r['bytes']} | {r['wire'] or '–'} "
                     f"| {label.get(r['count'], r['count']) or '–'} "
                     f"| {'yes' if r['ok'] else 'NO: expected ' + r['expect'] + (' / ' + r['expect_wire'] if r['expect_wire'] else '')} |")
    bad = [r for r in rows if not r["ok"]]
    summary = f"{len(rows) - len(bad)} of {len(rows)} recordings as expected"
    priv = [r for r in rows if r["private"]]
    if priv:
        pub = [r for r in rows if not r["private"]]
        summary += (f" (public {sum(r['ok'] for r in pub)} of {len(pub)}, "
                    f"private {sum(r['ok'] for r in priv)} of {len(priv)})")
    text = "\n".join(lines) + f"\n\n{summary}\n"
    for r in bad:
        text += f"- {r['run']}/{r['recording']}: {r['first']}\n"
    print(text, end="")
    if opt.report:
        Path(opt.report).write_text(text)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
