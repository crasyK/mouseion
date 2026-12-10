#!/usr/bin/env python3
"""The static check of the DR Tulu 2 rebuild.

    .venv/bin/python -I harnesses/dr-tulu2/9ef5fd0/checks/first_check.py [<dr-tulu2 checkout at 9ef5fd0>]

checks/fixtures/mock.jsonl is a recording of DR Tulu's own client (drtulu_run.py in the image mouseion/drtulu2:9ef5fd0)
against checks/mock_model.py, a scripted Chat Completions server, with DR Tulu's own search-and-terminal service over
the BrowseComp-Plus corpus (2026-12-10 on the PC); checks/fixtures/mock.world.jsonl is its world log. The script covers
search, browse | head, a page fetch that fails (404, three tries, the asset id in the error), a cached page, a reply
with malformed arguments and an unknown tool, a final answer with reasoning_details only. Checks:
  1. harness.yaml is what checks/build_yaml.py makes from the checkout (when given);
  2. the copy replays the mock recording token- and wire-identical, every request the same bytes;
  3. a one-byte change in a recorded request is caught;
  4. a one-byte change in a recorded service answer is caught.
Prints one line per check and ALL OK, or exits 1.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
RUN = [sys.executable, str(ENTRY / "run.py"), "replay"]


def replay(rec: Path, world: Path) -> tuple[int, str]:
    p = subprocess.run([*RUN, str(rec), "--world", str(world)], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def main() -> int:
    bad = 0

    def line(ok: bool, text: str) -> None:
        nonlocal bad
        bad += not ok
        print(("ok   " if ok else "FAIL ") + text)

    if len(sys.argv) > 1:
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "harness.yaml"
            subprocess.run([sys.executable, "-I", str(HERE / "build_yaml.py"), sys.argv[1], "--out", str(out)],
                           check=True)
            line(out.read_bytes() == (ENTRY / "harness.yaml").read_bytes(), "harness.yaml = build_yaml.py's output")
    rec, world = HERE / "fixtures" / "mock.jsonl", HERE / "fixtures" / "mock.world.jsonl"
    rc, out = replay(rec, world)
    line(rc == 0 and "TOKEN-IDENTICAL (6 of 6 chat requests also byte-identical)" in out
         and "\nWIRE-IDENTICAL" in out, "mock recording: token- and wire-identical, 6 of 6 same bytes")
    with tempfile.TemporaryDirectory() as d:
        lines = [json.loads(x) for x in rec.read_text("utf-8").splitlines() if x.strip()]
        t = lines[4]["req_text"]
        i = t.find('"content":"', t.find('"role":"tool"')) + 12
        lines[4]["req_text"] = t[:i] + ("X" if t[i] != "X" else "Y") + t[i + 1:]
        r2 = Path(d) / "req.jsonl"
        r2.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in lines), "utf-8")
        rc, out = replay(r2, world)
        line(rc == 1 and "NOT TOKEN-IDENTICAL" in out, "one byte changed in a request: caught")
        ws = [json.loads(x) for x in world.read_text("utf-8").splitlines() if x.strip()]
        k = next(n for n, e in enumerate(ws) if e.get("kind") == "http" and '"snippet"' in (e.get("resp") or ""))
        r = ws[k]["resp"]
        j = r.find('"snippet"') + 12
        ws[k]["resp"] = r[:j] + ("X" if r[j] != "X" else "Y") + r[j + 1:]
        w2 = Path(d) / "world.jsonl"
        w2.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ws), "utf-8")
        rc, out = replay(rec, w2)
        line(rc == 1 and "NOT TOKEN-IDENTICAL" in out, "one byte changed in a service answer: caught")
    print("ALL OK" if not bad else f"{bad} FAILED")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
