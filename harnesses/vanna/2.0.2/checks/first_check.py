"""The static check: the rebuild against Vanna 2.0.2's own bytes.

    .venv/bin/python harnesses/vanna/2.0.2/checks/first_check.py <vanna python> <scratch dir>

<vanna python> is checks/vanna-python.sh's (Python 3.12, vanna[openai] 2.0.2 and the recording image's lock). Nothing
leaves the machine: the original runs on 127.0.0.1 against the KIT stub (checks/kit_stub.py) behind a test instance
of Mouseion's recorder (mouseion_lib.capture). Checks:
  1. the ports (checks/port_check.py: prompt and tools from Vanna's builders, the CSV against pandas, the argument
     check against pydantic, the memory against DemoAgentMemory, the paths against LocalFileSystem);
  2. every scenario (checks/scenarios.py) run through the recording run's own launcher (mouseion_vanna.py: the
     notebook's agent and the world log) replays through run.py token- and wire-identical, every request
     byte-identical; s1-basic goes through the run's key forwarder (keyfwd.py, streaming) as the trials do;
  3. a one-byte change is caught: in a recorded request, in a row sqlite3 answered, in a uuid4 RunSqlTool drew.
Prints one line per check and ALL OK, or what fails.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ENTRY = Path(__file__).resolve().parent.parent
ROOT = ENTRY.parents[2]
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / "lib" / "py"))
from mouseion_lib import capture  # noqa: E402

LAUNCHER = ROOT / "runs" / "2026-12-10-vanna-rec1" / "mouseion_vanna.py"
KEYFWD = ROOT / "runs" / "2026-12-10-vanna-rec1" / "keyfwd.py"
VANNA_PY, SCRATCH = sys.argv[1], Path(sys.argv[2]).resolve()
VENV_PY = str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python")
fails: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


def sh(cmd: list[str], cwd: Path = SCRATCH, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False, env=env)


def replay(rec: Path, world: Path) -> tuple[bool, bool, str]:
    r = sh([VENV_PY, "-I", str(ENTRY / "run.py"), "replay", str(rec), "--world", str(world)])
    out = r.stdout
    token = next((x for x in out.splitlines() if x.startswith(("TOKEN-", "NOT TOKEN"))), "")
    wire = next((x for x in out.splitlines() if x.startswith(("WIRE", "NOT WIRE"))), "")
    return token, wire, out + r.stderr


SCRATCH.mkdir(parents=True, exist_ok=True)
# 1. the ports
r = sh([VANNA_PY, "-I", str(ENTRY / "checks" / "port_check.py")])
lines = r.stdout.strip().splitlines()
ok(f"port_check.py ({sum(x.startswith('OK') for x in lines)} checks)", lines[-1:] == ["ALL OK"],
   "; ".join(x for x in lines if x.startswith("FAIL"))[:400] + r.stderr[-300:])

# 2. the scenarios through the original
scen = SCRATCH / "scen"
sh([sys.executable, "-I", str(ENTRY / "checks" / "scenarios.py"), str(scen)])
kept: dict[str, Path] = {}
for d in sorted(p for p in scen.iterdir() if p.is_dir()):
    run = SCRATCH / "runs" / d.name
    for sub in ("rec", "work"):
        (run / sub).mkdir(parents=True, exist_ok=True)
    for f in (run / "rec").glob("*"):
        f.unlink()
    world = run / "world.jsonl"
    if world.exists():
        world.unlink()
    (run / "script.json").write_text((d / "script.json").read_text())
    trial = f"{d.name}__check01"
    stub, rec, url = capture.start(run, trial, stub_script=ENTRY / "checks" / "kit_stub.py")
    fwd = None
    try:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(run / "work"), "MOUSEION_TASKS": str(d / "tasks"),
               "MOUSEION_WORLD_LOG": str(world), "MOUSEION_MODEL": "z-ai/glm-5.3-flash",
               "OPENAI_BASE_URL": url, "OPENAI_API_KEY": capture.KEY}
        if d.name == "s1-basic":
            # the trials' path: Vanna with a placeholder key -> the key forwarder (streaming) -> the recorder
            port = capture.free_port()
            fwd = subprocess.Popen([sys.executable, "-I", str(KEYFWD), "--listen", f"127.0.0.1:{port}", "--upstream",
                                    url.split("/")[2]], env={"MOUSEION_PROXY_KEY": capture.KEY},
                                   stderr=open(run / "keyfwd.out", "w"))
            capture.wait_port(port)
            env["OPENAI_BASE_URL"] = f"http://127.0.0.1:{port}/" + url.split("/", 3)[3]
            env["OPENAI_API_KEY"] = "mouseion-sandbox-no-key"
        out = sh([VANNA_PY, str(LAUNCHER), d.name], cwd=run / "work", env=env)
        (run / "vanna.out").write_text(out.stdout + out.stderr)
    finally:
        if fwd:
            fwd.kill()
        capture.stop(stub, rec)
    lines = capture.keep(run, trial)
    if not lines:
        ok(f"{d.name}: recorded", False, (out.stdout + out.stderr)[-400:])
        continue
    token, wire, text = replay(run / "recording.jsonl", world)
    (run / "replay.txt").write_text(text)
    n = len([x for x in lines if x.get("path", "").endswith("/chat/completions") or
             str(x.get("url_path", "")).endswith("/chat/completions")])
    same = token.startswith("TOKEN-IDENTICAL (") and f"({n} of {n} requests also byte-identical" in token.replace(
        "chat requests", "requests")
    ok(f"{d.name}: {n} requests, token- and wire-identical, all bytes", same and wire.startswith("WIRE-IDENTICAL"),
       f"{token} | {wire}" if not (same and wire.startswith("WIRE-IDENTICAL")) else token)
    kept[d.name] = run

# 3. one-byte changes
if "s1-basic" in kept:
    run = kept["s1-basic"]
    recl = (run / "recording.jsonl").read_text().splitlines()
    worl = (run / "world.jsonl").read_text().splitlines()

    def mutated(rec_lines: list[str], world_lines: list[str], name: str) -> tuple[str, str]:
        m = SCRATCH / "mut" / name
        m.mkdir(parents=True, exist_ok=True)
        (m / "recording.jsonl").write_text("\n".join(rec_lines) + "\n")
        (m / "world.jsonl").write_text("\n".join(world_lines) + "\n")
        token, wire, _ = replay(m / "recording.jsonl", m / "world.jsonl")
        return token, wire

    # a byte of the first request whose body holds the items' rows (inside a tool message)
    k = next(i for i, x in enumerate(recl) if "apple" in json.loads(x).get("req_text", ""))
    e = json.loads(recl[k])
    e["req_text"] = e["req_text"].replace("apple", "applf", 1)
    t, w = mutated(recl[:k] + [json.dumps(e)] + recl[k + 1:], worl, "request")
    ok("a changed byte in a recorded request is caught", t.startswith("NOT TOKEN"), t)
    # a value sqlite3 answered
    wl = [json.loads(x) for x in worl]
    k = next(i for i, x in enumerate(wl) if x["kind"] == "sql" and x.get("rows") and "apple" in json.dumps(x["rows"]))
    wl[k]["rows"] = json.loads(json.dumps(wl[k]["rows"]).replace("apple", "applf", 1))
    t, w = mutated(recl, [json.dumps(x, ensure_ascii=False) for x in wl], "world-row")
    ok("a changed byte in a row sqlite3 answered is caught", t.startswith("NOT TOKEN"), t)
    # a uuid4 RunSqlTool drew
    wl = [json.loads(x) for x in worl]
    k = next(i for i, x in enumerate(wl) if x["kind"] == "uuid4")
    v = wl[k]["value"]
    wl[k]["value"] = ("0" if v[0] != "0" else "1") + v[1:]
    t, w = mutated(recl, [json.dumps(x, ensure_ascii=False) for x in wl], "world-uuid")
    ok("a changed byte in a uuid4 is caught", t.startswith("NOT TOKEN"), t)

print("ALL OK" if not fails else f"FAILED: {', '.join(fails)}")
sys.exit(1 if fails else 0)
