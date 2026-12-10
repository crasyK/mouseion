#!/usr/bin/env python3
"""The static check of the GPT-Researcher 3.8.0 rebuild: GPT-Researcher's own code, offline, against the copy.

    .venv/bin/python -I harnesses/gpt-researcher/3.8.0/checks/first_check.py \
        <gptr python> <bcp python> <bcp checkout> <qwen3 tokenizer dir> <scratch dir>

(<gptr python>: checks/gptr-python.sh; <bcp python>: Open Deep Research's checks/bcp-python.sh; the tokenizer:
Qwen/Qwen3-0.6B at c1899de289a0.) Steps, one line each:
1. build_yaml.py in GPT-Researcher's Python writes the three harness files again: byte-equal to the committed ones;
2. port_check.py: the runner's ports against GPT-Researcher's own splitter, context filter and answer parsing;
3. each scenario of scenarios.py: BrowseComp-Plus's search over checks/corpus.json (bcp_retriever_server.py
   --stub-corpus, the run's world server) and GPT-Researcher through the run's launcher (gptr_side.py, sockets
   blocked, the model answered in process), then the copy's replay of that recording and world log: TOKEN- and
   WIRE-IDENTICAL, exit 0;
4. one-byte changes the replay must catch: in a request body, in a search answer, in the run's date.
Prints "ALL OK" or the failures.
"""
from __future__ import annotations

import json
import os
import random
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
MOUSEION = ENTRY.parents[2]
RUN_DIR = MOUSEION / "runs" / "2026-12-10-gpt-researcher-rec1"
PY = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python"
SCENARIOS = ("main", "retries", "no_results", "report_fallback", "report_fails")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def replay(rec: Path, world: Path) -> tuple[int, str]:
    p = subprocess.run([str(PY), str(ENTRY / "run.py"), "replay", str(rec), "--world", str(world)],
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def scenario(name: str, gptr_py: str, bcp_py: str, bcp: str, tok: str, out: Path) -> tuple[Path, Path]:
    d = out / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    world = d / "world.jsonl"
    port = free_port()
    srv = subprocess.Popen([bcp_py, "-I", str(RUN_DIR / "bcp_retriever_server.py"), "--bcp", bcp, "--log", str(world),
                            "--stub-corpus", str(HERE / "corpus.json"), "--port", str(port), "--",
                            "--index-path", "/nonexistent"], stdout=open(d / "server.out", "w"),
                           stderr=subprocess.STDOUT, env={**os.environ, "MOUSEION_QWEN3_TOKENIZER": tok})
    try:
        for _ in range(200):
            if "retriever on" in (d / "server.out").read_text("utf-8", "replace"):
                break
            if srv.poll() is not None:
                raise SystemExit(f"{name}: the world server died: {(d / 'server.out').read_text()[-500:]}")
            time.sleep(0.1)
        p = subprocess.run([gptr_py, "-I", str(HERE / "gptr_side.py"), "--run-dir", str(RUN_DIR), "--scenario", name,
                            "--out", str(d), "--world", str(world), "--retriever-port", str(port)],
                           capture_output=True, text=True, cwd=d, timeout=600)
        if p.returncode != 0:
            raise SystemExit(f"{name}: GPT-Researcher's side failed: {p.stderr[-1500:]}")
    finally:
        srv.terminate()
        srv.wait()
    return d / "recording.jsonl", world


def mutate_line(src: Path, dst: Path, pick, field: str) -> None:
    lines = [json.loads(x) for x in src.read_text("utf-8").splitlines() if x.strip()]
    e = pick(lines)
    s = e[field]
    i = len(s) // 2
    while not s[i].isalpha():
        i += 1
    e[field] = s[:i] + ("x" if s[i] != "x" else "y") + s[i + 1:]
    dst.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), "utf-8")


def main() -> int:
    gptr_py, bcp_py, bcp, tok, scratch = sys.argv[1:6]
    out = Path(scratch)
    out.mkdir(parents=True, exist_ok=True)
    ok = True

    def line(good: bool, text: str) -> None:
        nonlocal ok
        ok &= good
        print(("OK   " if good else "FAIL ") + text)

    y = out / "yaml"
    shutil.rmtree(y, ignore_errors=True)
    y.mkdir()
    p = subprocess.run([gptr_py, "-I", str(HERE / "build_yaml.py"), str(y)], capture_output=True, text=True)
    same = p.returncode == 0 and all((y / f).read_bytes() == (ENTRY / f).read_bytes()
                                     for f in ("harness.yaml", "agent.yaml", "queries.yaml"))
    line(same, "harness files: build_yaml.py from GPT-Researcher's prompts gives the committed files byte for byte"
         + ("" if same else f" ({p.stderr[-300:]})"))
    p = subprocess.run([gptr_py, "-I", str(HERE / "port_check.py"), "400"], capture_output=True, text=True)
    line(p.returncode == 0 and "PORT CHECK OK" in p.stdout,
         "ports: " + "; ".join(x for x in p.stdout.splitlines() if x and not x.startswith(("PORT", "FAIL")))
         + ("" if p.returncode == 0 else " " + p.stdout[-300:]))
    recs = {}
    for name in SCENARIOS:
        rec, world = scenario(name, gptr_py, bcp_py, bcp, tok, out)
        recs[name] = (rec, world)
        rc, text = replay(rec, world)
        verdicts = [x for x in text.splitlines() if x.startswith(("TOKEN", "NOT", "WIRE"))]
        n = sum(1 for _ in rec.open())
        line(rc == 0 and any(v.startswith("TOKEN-IDENTICAL (") for v in verdicts)
             and any(v.startswith("WIRE-IDENTICAL (") for v in verdicts),
             f"scenario {name}: {n} requests; " + "; ".join(verdicts))
    rec, world = recs["main"]
    m = out / "mut"
    m.mkdir(exist_ok=True)
    mutate_line(rec, m / "req.jsonl", lambda ls: ls[1], "req_text")
    rc, text = replay(m / "req.jsonl", world)
    line(rc != 0 and "NOT TOKEN-IDENTICAL" in text, "a one-byte change in the sub-queries request is caught")
    mutate_line(world, m / "world-search.jsonl", lambda ls: next(x for x in ls if x.get("kind") == "search"
                                                                and len(x["resp_text"]) > 100), "resp_text")
    rc, text = replay(rec, m / "world-search.jsonl")
    line(rc != 0 and "NOT TOKEN-IDENTICAL" in text, "a one-byte change in a search answer is caught")
    ls = [json.loads(x) for x in world.read_text("utf-8").splitlines() if x.strip()]
    for x in ls:
        if x.get("kind") == "start":
            x["date_utc"] = x["date_utc"].replace("1", "2", 1)
    (m / "world-date.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in ls), "utf-8")
    rc, text = replay(rec, m / "world-date.jsonl")
    line(rc != 0 and "NOT TOKEN-IDENTICAL" in text, "a one-byte change in the run's date is caught")
    # GPT-Researcher's own 300 s deadline (wire.timed_out): main's sub-queries request answered after 400 s and sent
    # again while that answer was still coming (GPT-Researcher had given up) is a timeout the copy asks again; the
    # same answer ending before the next request is one GPT-Researcher kept, so the second request is caught.
    ls = [json.loads(x) for x in rec.read_text("utf-8").splitlines() if x.strip()]
    again = dict(ls[1])
    t = [(0.0, 2.0), (10.0, 400.0), (330.0, 5.0), (340.0, 30.0)]
    timed = [ls[0], ls[1], again, ls[2]]
    for i, (e, (ts, lat)) in enumerate(zip(timed, t)):
        timed[i] = {**e, "seq": i + 1, "ts": ts, "latency_s": lat, "ttfb_s": min(lat, 1.0)}
    (m / "timeout.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in timed), "utf-8")
    rc, text = replay(m / "timeout.jsonl", world)
    line(rc == 0 and "TOKEN-IDENTICAL (4 of 4" in text and "timed out after 300" in text,
         "an answer GPT-Researcher abandoned at its 300 s deadline is asked again: TOKEN-IDENTICAL")
    timed[1] = {**timed[1], "latency_s": 200.0}
    (m / "kept.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in timed), "utf-8")
    rc, text = replay(m / "kept.jsonl", world)
    line(rc != 0, "the same answer ending before the next request (kept, no timeout) is caught")
    print("ALL OK" if ok else "FAILURES")
    return 0 if ok else 1


if __name__ == "__main__":
    random.seed(0)
    sys.exit(main())
