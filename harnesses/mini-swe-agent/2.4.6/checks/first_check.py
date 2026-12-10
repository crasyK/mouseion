"""The static check: the rebuild against mini-swe-agent 2.4.6's own bytes (checks/mini_side.py's output).

    .venv/bin/python harnesses/mini-swe-agent/2.4.6/checks/first_check.py <mini.yaml> <ref dir> <scenario dir>

<ref dir> holds one mini_side.py output folder per scenario (main, retry, format3, roundtrip; board optional),
<scenario dir> the scenarios (checks/scenarios.py). Checks:
  1. harness.yaml's texts are mini.yaml's (system, instance, format error; tools.py's observation template);
  2. the first request: system and user message rendered by the rebuild from the scenario's task and machine, and
     the tool, equal mini's, byte for byte;
  3. LiteLLM's re-send of 21 reply shapes (wire.resend) against what mini sent back for each;
  4. every scenario's recording replays through run.py token- and wire-identical, byte for byte;
  5. a one-byte change in a recorded request is caught by both verdicts.
Prints one line per check and ALL OK, or what fails.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import run  # noqa: E402
import tools  # noqa: E402
import wire  # noqa: E402

MINI_YAML, REF, SCEN = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
fails: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


# 1. texts
mini = yaml.safe_load(MINI_YAML.read_text("utf-8"))
h = run.load()
ok("system prompt = mini.yaml system_template rendered",
   h["prompt"] == tools.render(mini["agent"]["system_template"]))
ok("instance_template = mini.yaml's", run.hook_with(h, "instance")["instance_template"] == mini["agent"]["instance_template"])
ok("format_error_template = mini.yaml's",
   run.hook_with(h, "format_error")["format_error_template"] == mini["model"]["format_error_template"])
ok("observation_template = mini.yaml's", tools.OBSERVATION_TEMPLATE == mini["model"]["observation_template"])

# 2. the first request, rebuilt from scratch
for name in ("main", "board"):
    scen_path, ref = SCEN / f"{name}.json", REF / name / "req1.bin"
    if not (scen_path.exists() and ref.exists()):
        continue
    s = json.loads(scen_path.read_text("utf-8"))
    mine_user = run.instance_message(run.hook_with(h, "instance")["instance_template"], s["task"], s["uname"])
    request = {"system": h["prompt"], "messages": [{"role": "user", "text": mine_user}],
               "tools": [{"name": k, "description": v["description"], "input": v["input"]} for k, v in h["tools"].items()]}
    model = s["model"].split("/", 1)[1] if s["model"].startswith("openai/") else s["model"]
    body = wire.dumps(wire.main_body(request, wire.WireConfig(model, s["effort"]), wire.Notes()))
    theirs = ref.read_text("utf-8")
    ok(f"first request ({name}) byte-identical", body == theirs,
       f"{len(body.encode())} bytes" if body == theirs else run.compare.first_byte_difference(body, theirs, "mini"))

# 3. LiteLLM's re-send of reply shapes
s = json.loads((SCEN / "roundtrip.json").read_text("utf-8"))
reqs = [r for r in json.loads((REF / "roundtrip" / "requests.json").read_text("utf-8")) if r["method"] == "POST"]
sent = [m for m in json.loads(reqs[-1]["body"])["messages"] if m["role"] == "assistant"]
bad = [i for i, (v, m) in enumerate(zip(s["variants"], sent)) if wire.dumps(wire.resend(v)) != wire.dumps(m)]
ok(f"LiteLLM re-send of {len(s['variants'])} reply shapes", not bad and len(sent) == len(s["variants"]),
   f"differ: {bad}" if bad else "")

# 4. replays
for name in ("main", "retry", "format3", "roundtrip", "board"):
    rec = REF / name / "recording.jsonl"
    if not rec.exists():
        continue
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = run.replay(str(rec), Namespace(report=None, log=None))
    out = buf.getvalue()
    verdict = [line for line in out.splitlines() if "IDENTICAL" in line]
    n = sum(1 for line in out.splitlines() if line.startswith("request "))
    allbytes = n > 0 and out.count("same bytes") == n
    ok(f"replay {name}", code == 0 and allbytes, "; ".join(verdict))

# 5. one byte changed
rec = (REF / "main" / "recording.jsonl").read_text("utf-8").split("\n")
for i, line in enumerate(rec):
    if line and "30.0 1E-5" in json.loads(line)["req_text"]:
        e = json.loads(line)
        t = e["req_text"]
        j = t.index("30.0 1E-5")
        e["req_text"] = t[:j] + "31" + t[j + 2:]
        rec[i] = json.dumps(e, ensure_ascii=False)
        break
with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
    f.write("\n".join(rec))
buf = io.StringIO()
with redirect_stdout(buf):
    code = run.replay(f.name, Namespace(report=None, log=None))
Path(f.name).unlink()
out = buf.getvalue()
ok("a one-byte change is caught", code != 0 and "NOT TOKEN-IDENTICAL" in out and "NOT WIRE-IDENTICAL" in out,
   next((x for x in out.splitlines() if x.startswith("NOT WIRE")), ""))

print("ALL OK" if not fails else f"FAILED: {', '.join(fails)}")
sys.exit(1 if fails else 0)
