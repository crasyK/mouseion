#!/usr/bin/env python3
"""The rebuild's static check: ChatDev 2.2.0 itself, offline, against a scripted stand-in model, replayed by run.py.

    python3 first_check.py --chatdev <ChatDev-2.2.0 source> --python <its venv's python> [--work DIR]

The source is the v2.2.0 tarball (research/chatdev-versions/README.md: sha256 1b99bb7e…); its environment is
`uv sync --frozen --python 3.12 --no-install-package pycairo --no-install-package rlpycairo` in it. Each scenario
runs the recording launcher (runs/2026-12-10-chatdev-rec1/mouseion_chatdev.py) on the smoke task behind Mouseion's
test recorder with checks/chatdev_stub.py as the model (lib/py/mouseion_lib/capture.py), with every connection off
the loopback refused (a sitecustomize) and uv offline. ChatDev runs from a tree of links to the source whose
WareHouse and logs are the scenario's own folders (as the image's /opt/chatdev), so uv runs outside ChatDev's own
project as in the container.

Checks: every scenario replays token-, byte- and wire-identical (run.py replay); the scheduler port follows ChatDev
(port_check.py); a one-byte change of a recorded request, of a recorded tool result in the world log and of a
harness file each make the replay fail. Prints ALL OK or what failed.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
MOUSEION = ENTRY.parents[2]
RUNS = MOUSEION / "runs" / "2026-12-10-chatdev-rec1"
VENV = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python"
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / "lib" / "py"))
from mouseion_lib import capture  # noqa: E402

SCENARIOS = {
    "random-3": {"policy": "random", "seed": 3, "budget": 70},
    "random-4": {"policy": "random", "seed": 4, "budget": 70, "p_tools": 0.8, "max_tool_rounds": 3},
    "random-5": {"policy": "random", "seed": 5, "budget": 70},
    "edge": {"policy": "edge", "seed": 6, "budget": 40},
    "loop": {"policy": "loop", "seed": 7},
}
BLOCK = """import socket
_real = socket.socket.connect
def _connect(self, address):
    host = address[0] if isinstance(address, tuple) else address
    if isinstance(host, str) and host not in ("127.0.0.1", "localhost", "::1") and self.family != socket.AF_UNIX:
        raise OSError(101, "Network is unreachable (Mouseion's check is offline)")
    return _real(self, address)
socket.socket.connect = _connect
"""


def root_for(src: Path, run: Path) -> Path:
    """A tree of links to ChatDev's source whose WareHouse and logs are the run's own (as the image's)."""
    root = run / "chatdev"
    root.mkdir()
    for p in src.iterdir():
        if p.name in ("WareHouse", "logs", ".venv"):
            continue
        (root / p.name).symlink_to(p)
    (run / "WareHouse").mkdir()
    (run / "logs").mkdir()
    (root / "WareHouse").symlink_to(run / "WareHouse")
    (root / "logs").symlink_to(run / "logs")
    return root


def scenario(name: str, scen: dict, src: Path, python: str, work: Path) -> Path:
    run = work / name
    shutil.rmtree(run, ignore_errors=True)
    run.mkdir(parents=True)
    (run / "script.json").write_text(json.dumps(scen))
    block = run / "block"
    block.mkdir()
    (block / "sitecustomize.py").write_text(BLOCK)
    root = root_for(src, run)
    stub, rec, url = capture.start(run, name, stub_script=HERE / "chatdev_stub.py")
    env = {"PATH": os.environ["PATH"], "HOME": str(run), "BASE_URL": url, "API_KEY": capture.KEY,
           "PYTHONPATH": str(block), "UV_OFFLINE": "1", "UV_PYTHON_DOWNLOADS": "never", "UV_NO_CACHE": "1",
           "CHATDEV_ROOT": str(root), "MOUSEION_TASKS": str(RUNS / "tasks.json"),
           "MOUSEION_WORLD_LOG": str(run / "world.jsonl"), "MOUSEION_WORK": str(run / "work"),
           "MOUSEION_MODEL": "z-ai/glm-5.3-flash", "PYTHONHASHSEED": str(scen.get("seed", 0))}
    try:
        p = subprocess.run([python, str(RUNS / "mouseion_chatdev.py"), "smoke"], text=True, capture_output=True,
                           env=env, timeout=1200, cwd=run)
        (run / "chatdev.out").write_text(p.stdout + "\n---\n" + p.stderr)
    finally:
        capture.stop(stub, rec)
    capture.keep(run, name)
    if p.returncode != 0:
        raise SystemExit(f"{name}: ChatDev exited {p.returncode} (see {run / 'chatdev.out'})")
    return run


def replay(run: Path, rec: Path | None = None, world: Path | None = None, entry: Path = ENTRY) -> tuple[int, str]:
    p = subprocess.run([str(VENV), str(entry / "run.py"), "replay", str(rec or run / "recording.jsonl"), "--world",
                        str(world or run / "world.jsonl")], text=True, capture_output=True)
    return p.returncode, p.stdout + p.stderr


def flip(text: str, at: str) -> str:
    """One byte changed: the first letter after `at`."""
    i = text.index(at) + len(at)
    while not text[i].isalpha():
        i += 1
    return text[:i] + ("x" if text[i] != "x" else "y") + text[i + 1:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chatdev", required=True)
    ap.add_argument("--python", required=True)
    ap.add_argument("--work")
    a = ap.parse_args()
    src = Path(a.chatdev).resolve()
    work = Path(a.work or tempfile.mkdtemp(prefix="chatdev-check-")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    bad: list[str] = []
    runs = {}
    for name, scen in SCENARIOS.items():
        run = scenario(name, scen, src, a.python, work)
        runs[name] = run
        rc, out = replay(run)
        verdicts = [x for x in out.splitlines() if "IDENTICAL" in x]
        ok = rc == 0 and any(x.startswith("TOKEN-IDENTICAL") and "also byte-identical" in x for x in verdicts) \
            and any(x.startswith("WIRE-IDENTICAL") for x in verdicts)
        n = sum(1 for _ in open(run / "recording.jsonl"))
        print(f"{name}: {n} requests; {'; '.join(verdicts)}")
        if not ok:
            bad.append(f"{name}: replay failed\n{out[-3000:]}")
        p = subprocess.run([str(VENV), str(HERE / "port_check.py"), str(ENTRY / "ChatDev_v1.yaml"),
                            str(run / "recording.jsonl"), str(run / "world.jsonl")], text=True, capture_output=True)
        print(f"  port: {p.stdout.strip().splitlines()[-1]}")
        if p.returncode != 0:
            bad.append(f"{name}: port check failed\n{p.stdout[-2000:]}")
    # the time-out, the loop limit and the edge calls happened as the scenarios meant
    edge = [json.loads(x) for x in open(runs["edge"] / "world.jsonl")]
    if not any(x["kind"] == "uv" and x.get("timed_out") for x in edge):
        bad.append("edge: no uv command timed out")
    loop = [json.loads(x) for x in open(runs["loop"] / "recording.jsonl")]
    if sum(1 for x in loop if "You are Programmer" in x["req_text"] and "round 0" in x["req_text"]) < 50:
        bad.append("loop: the first execution didn't reach the tool loop limit")

    # one-byte changes are caught
    run = runs["random-3"]
    mut = work / "mutations"
    mut.mkdir(exist_ok=True)
    lines = (run / "recording.jsonl").read_text().splitlines()
    e = json.loads(lines[len(lines) // 2])
    e["req_text"] = flip(e["req_text"], '"input_text","text":"')
    lines[len(lines) // 2] = json.dumps(e, ensure_ascii=False)
    (mut / "recording.jsonl").write_text("\n".join(lines) + "\n")
    rc, out = replay(run, rec=mut / "recording.jsonl")
    print(f"mutation (a recorded request): exit {rc}")
    if rc == 0:
        bad.append("a one-byte change of a recorded request went unnoticed")
    wl = (run / "world.jsonl").read_text().splitlines()
    k = next(i for i, x in enumerate(wl) if json.loads(x)["kind"] == "tool" and "result" in json.loads(x))
    x = json.loads(wl[k])
    x["result"] = json.loads(flip(json.dumps(x["result"], ensure_ascii=False), '": "'))
    wl[k] = json.dumps(x, ensure_ascii=False)
    (mut / "world.jsonl").write_text("\n".join(wl) + "\n")
    rc, out = replay(run, world=mut / "world.jsonl")
    print(f"mutation (a tool result in the world log): exit {rc}")
    if rc == 0:
        bad.append("a one-byte change of a tool result went unnoticed")
    copy = mut / "entry"
    shutil.copytree(ENTRY, copy, ignore=shutil.ignore_patterns("__pycache__", "checks"))
    f = copy / "nodes" / "programmer-coding.yaml"
    f.write_text(flip(f.read_text(), "prompt: \"ChatDev is a "))
    rc, out = replay(run, entry=copy)
    print(f"mutation (a harness file's prompt): exit {rc}")
    if rc == 0:
        bad.append("a one-byte change of a harness file went unnoticed")

    for b in bad:
        print("FAILED:", b)
    print("ALL OK" if not bad else f"{len(bad)} FAILED")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
