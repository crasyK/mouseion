#!/usr/bin/env python3
"""The static check of the DeerFlow 2.2.0 rebuild: DeerFlow's own code, offline, against the copy.

    .venv/bin/python -I harnesses/deerflow/2.2.0/checks/first_check.py <deer-flow checkout> <scratch dir> [recording ...]

(<deer-flow checkout>: bytedance/deer-flow at v2.2.0 with its backend's environment, `cd backend && uv sync --frozen
--no-dev`; recordings: Mouseion proxy recordings with their world logs beside them, default the first recording run's
eleven, `recordings/openrouter/`.) Steps, one line each:
1. build_yaml.py writes harness.yaml and summary.yaml again: byte-equal to the committed ones;
2. for each recording: DeerFlow through the run's launcher (deerflow_side.py: sockets blocked, the model answered in
   process with the recording's answers in order, `replay:` in scenarios.py), its searches answered from the
   recording's world log (replay_search.py); DeerFlow's requests equal the recorded ones apart from the artifact
   handles (a hash of the thread id) and the name lookup's error text; then the copy's replay of that offline
   recording and world log: TOKEN- and WIRE-IDENTICAL, exit 0;
3. one-byte changes the replay must catch, on the first offline run with a summary and an externalized output: in a
   request body, in a search answer, in the thread id (the handles), in a tool message id.
Prints "ALL OK" or the failures.
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
MOUSEION = ENTRY.parents[2]
RUN_DIR = MOUSEION / "runs" / "2026-12-10-deerflow-rec1"
PY = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python"
DEFAULT = ("smoke__GwafkOm bcp-244__AABiW86 bcp-413__XxZsLAg bcp-481__UHQukvR bcp-502__Sfj7QH3 bcp-513__alrrgxD "
           "bcp-673__yKHzwDF bcp-747__Gxyp4g2 bcp-769__1luZ0f8 bcp-876__If7Axp7 bcp-1089__xDEBlN4").split()


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def replay(rec: Path, world: Path) -> tuple[int, str]:
    p = subprocess.run([str(PY), str(ENTRY / "run.py"), "replay", str(rec), "--world", str(world)],
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def offline(rid: str, deerflow: Path, out: Path) -> tuple[Path, Path]:
    src = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / "recordings" / "openrouter"
    rec, world_src = src / f"{rid}.jsonl", src / f"{rid}.world.jsonl"
    d = out / rid
    if d.exists():
        for f in sorted(d.rglob("*"), reverse=True):
            f.unlink() if f.is_file() or f.is_symlink() else f.rmdir()
    (d / "home").mkdir(parents=True)
    question = json.loads(world_src.read_text("utf-8").splitlines()[0])["question"]
    (d / "q.txt").write_text(question, "utf-8")
    world = d / "world.jsonl"
    port = free_port()
    srv = subprocess.Popen([sys.executable, "-I", str(HERE / "replay_search.py"), "--from", str(world_src),
                            "--world", str(world), "--port", str(port)], stdout=subprocess.PIPE, text=True)
    try:
        assert srv.stdout is not None and "replay search" in srv.stdout.readline()
        env = {**os.environ, "DEER_FLOW_SRC": str(deerflow), "DEER_FLOW_HOME": str(d / "home")}
        subprocess.run([str(deerflow / "backend" / ".venv" / "bin" / "python"), str(HERE / "deerflow_side.py"),
                        "--run-dir", str(RUN_DIR), "--scenario", f"replay:{rec}", "--out", str(d), "--world", str(world),
                        "--question-file", str(d / "q.txt"), "--search-port", str(port)],
                       cwd=deerflow / "backend", env=env, capture_output=True, text=True, timeout=900)
    finally:
        srv.terminate()
    return d / "recording.jsonl", world


def same_as_recorded(rid: str, rec: Path) -> bool:
    norm = (lambda t: re.sub(r"art_[0-9a-f]{8}", "art_X", re.sub(r"\[Errno -\d+\] [^\"\\]*", "[Errno]", t)))
    a = [json.loads(x) for x in (next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / "recordings" / "openrouter" / f"{rid}.jsonl").read_text("utf-8").splitlines()]
    b = [json.loads(x) for x in rec.read_text("utf-8").splitlines()]
    a.sort(key=lambda x: x["seq"])
    return len(a) == len(b) and all(norm(x["req_text"]) == norm(y["req_text"]) for x, y in zip(a, b))


def mutate(src: Path, dst: Path, edit) -> None:
    lines = src.read_text("utf-8").splitlines()
    dst.write_text("\n".join(edit(lines)) + "\n", "utf-8")


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    deerflow, scratch = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    ids = sys.argv[3:] or DEFAULT
    failures: list[str] = []

    def line(good: bool, text: str) -> None:
        print(("ok    " if good else "FAIL  ") + text, flush=True)
        if not good:
            failures.append(text)

    p = subprocess.run([str(PY), str(HERE / "build_yaml.py"), "--check"], capture_output=True, text=True)
    line(p.returncode == 0, "build_yaml.py writes the committed harness.yaml and summary.yaml")
    probe = None
    for rid in ids:
        rec, world = offline(rid, deerflow, scratch)
        line(rec.exists() and same_as_recorded(rid, rec), f"{rid}: DeerFlow offline sends the recorded requests")
        rc, text = replay(rec, world)
        good = rc == 0 and "\nTOKEN-IDENTICAL" in text and "\nWIRE-IDENTICAL" in text
        line(good, f"{rid}: the copy's replay of the offline run is token- and wire-identical")
        if good and probe is None and "outputs written: 0" not in text and "summary requests: 0" not in text:
            probe = (rec, world)
    if probe is None:
        line(False, "no offline run with a summary and an externalized output for the one-byte changes")
        print("FAILURES" if failures else "ALL OK")
        return 1
    rec, world = probe
    bad = scratch / "mutated"
    bad.mkdir(exist_ok=True)

    def caught(rec2: Path, world2: Path, what: str) -> None:
        rc, text = replay(rec2, world2)
        line(rc != 0 and "NOT TOKEN-IDENTICAL" in text, f"a one-byte change {what} is caught")

    def body(lines: list[str]) -> list[str]:
        e = json.loads(lines[2])
        e["req_text"] = e["req_text"].replace('"top_p":0.95', '"top_p":0.96', 1)
        return [*lines[:2], json.dumps(e, ensure_ascii=False), *lines[3:]]
    mutate(rec, bad / "body.jsonl", body)
    caught(bad / "body.jsonl", world, "in a request body")

    def search(lines: list[str]) -> list[str]:
        out, done = [], False
        for x in lines:
            e = json.loads(x)
            if not done and e.get("kind") == "search" and '"title": "' in e["resp_text"]:
                i = e["resp_text"].index('"title": "') + len('"title": "')
                e["resp_text"] = e["resp_text"][:i] + ("b" if e["resp_text"][i] != "b" else "c") + e["resp_text"][i + 1:]
                done = True
            out.append(json.dumps(e, ensure_ascii=False))
        return out
    mutate(world, bad / "search.world.jsonl", search)
    caught(rec, bad / "search.world.jsonl", "in a search answer")

    def thread(lines: list[str]) -> list[str]:
        e = json.loads(lines[0])
        t = e["thread_id"]
        e["thread_id"] = t[:-1] + ("0" if t[-1] != "0" else "1")
        return [json.dumps(e, ensure_ascii=False), *lines[1:]]
    mutate(world, bad / "thread.world.jsonl", thread)
    caught(rec, bad / "thread.world.jsonl", "in the thread id")

    def tool_id(lines: list[str]) -> list[str]:
        out, old = [], None
        for x in lines:
            e = json.loads(x)
            if e.get("kind") == "state":
                for row in e["ids"]:
                    if row[1] == "tool" and old is None:
                        old = row[0]
                    if row[0] == old:
                        row[0] = old[:-1] + ("0" if old[-1] != "0" else "1")
            out.append(json.dumps(e, ensure_ascii=False))
        return out
    mutate(world, bad / "toolid.world.jsonl", tool_id)
    rc, text = replay(rec, bad / "toolid.world.jsonl")
    # a tool message's id seeds its handles only when its result names a file: the first such may come later
    line(rc != 0 or "artifact handles: 0" in text, "a one-byte change in a tool message id is caught (or seeds no handle)")
    print("FAILURES" if failures else "ALL OK")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
