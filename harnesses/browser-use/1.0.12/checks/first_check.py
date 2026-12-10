"""The static check: the rebuild against browser-use 1.0.12's own bytes (checks/bu_side.py's output).

    .venv/bin/python harnesses/browser-use/1.0.12/checks/first_check.py <ref dir> <scenario dir>

<ref dir> holds one bu_side.py output folder per scenario (checks/scenarios.py), <scenario dir> the scenarios.
Checks:
  1. the texts: harness.yaml's prompt, tools, delivery texts and side.py's / tools.py's texts are browser-use's;
  2. the first request rebuilt from scratch (the harness, the task, the workspace) equals browser-use's, byte for
     byte, with and without an effort and extra instructions;
  3. the side calls' fixed parts: the judge's output tool and the summary request's settings;
  4. pydantic_core's number forms (checks/float_cases.json) and the compaction trigger's character counts;
  5. every scenario's recording replays through run.py token- and wire-identical, byte for byte;
  6. a one-byte change in a recorded request, and one in a recorded cell's output, are caught.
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

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import run  # noqa: E402
import side  # noqa: E402
import tools  # noqa: E402
import wire  # noqa: E402

REF, SCEN = Path(sys.argv[1]), Path(sys.argv[2])
NAMES = ("main", "delivery", "text", "repairs", "compaction", "errors", "options", "mixed")
fails: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


def body_of(name: str, n: int) -> tuple[dict, str]:
    text = (REF / name / f"req{n}.bin").read_text("utf-8")
    return json.loads(text), text


# 1. texts
texts = json.loads((REF / "main" / "texts.json").read_text("utf-8"))
values = {"WORKSPACE": "/w", "EXTRA": ""}
h = run.load(values)
ok("prompt = SYSTEM_PROMPT + LOCAL_PROMPT", h["prompt"] == texts["SYSTEM_PROMPT"] + "\n" + texts["LOCAL_PROMPT"])
ok("deliver text = DELIVER_NOW", run.hook_with(h, "deliver")["text"] == texts["DELIVER_NOW"])
ok("NOT_RUN = browser-use's", run.hook_with(h, "deliver")["not_run"] == texts["NOT_RUN"] == tools.NOT_RUN)
ok("repair text = DELIVERY_REPAIR", run.hook_with(h, "reply")["repair"] == texts["DELIVERY_REPAIR"])
same = [k for k, v in (("SUMMARY_SYSTEM", side.SUMMARY_SYSTEM), ("SUMMARY_PROMPT", side.SUMMARY_PROMPT),
                       ("CHECKPOINT", side.CHECKPOINT), ("JUDGE_PROMPT", side.JUDGE_PROMPT),
                       ("CACHED_ASK", side.CACHED_ASK), ("NO_TIME", tools.NO_TIME), ("RESTARTED", tools.RESTARTED),
                       ("MAX_OUTPUT_CHARS", tools.MAX_OUTPUT_CHARS), ("MAX_TRACE_CHARS", side.MAX_TRACE_CHARS),
                       ("MAX_PART_CHARS", side.MAX_PART_CHARS), ("MAX_TASK_CHARS", side.MAX_TASK_CHARS))
        if texts[k] != v]
ok("side.py and tools.py texts = browser-use's", not same, ", ".join(same))

# 2. the first request, rebuilt from scratch
for name in ("main", "options"):
    s = json.loads((SCEN / f"{name}.json").read_text("utf-8"))
    theirs, theirs_text = body_of(name, 1)
    ws = json.loads(theirs["messages"][1]["content"].split("(JSON string): ", 1)[1].split(". The REPL", 1)[0])
    extend = (s.get("agent_kwargs") or {}).get("extend_system_message")
    hv = {"WORKSPACE": ws, "EXTRA": "\n" + extend if extend else ""}
    hh = run.load(hv)
    cfg = wire.WireConfig(s["model"], (s.get("llm_kwargs") or {}).get("reasoning_effort", ""))
    first: list[str] = []

    class First(run.Host):  # the engine renders its first request; the host writes it and stops
        def model(self, request):
            first.append(wire.dumps(wire.main_body(request, cfg, wire.Notes())))
            raise run.HostEnd("first request only")

        def call(self, id, input):
            return run.ALLOW

    run.run(hh, First(s["task"], hv))
    mine = first[0]
    ok(f"first request ({name}) byte-identical", mine == theirs_text,
       f"{len(mine.encode())} bytes" if mine == theirs_text else run.compare.first_byte_difference(mine, theirs_text, "bu"))

# 3. the side calls' fixed parts
judge_req, _ = body_of("text", 4)
ok("judge_run's final_result tool = Pydantic AI's", judge_req["tools"] == wire.tool_defs([side.JUDGE_TOOL])
   and judge_req["tool_choice"] == "required" and judge_req["messages"][0]["content"] == side.JUDGE_PROMPT)
summary_req, _ = body_of("compaction", 4)
ok("summary request: SUMMARY_SYSTEM, 12,000 tokens, low effort, no tools",
   summary_req["messages"][0]["content"] == side.SUMMARY_SYSTEM and summary_req["max_completion_tokens"] == 12000
   and summary_req["reasoning_effort"] == "low" and "tools" not in summary_req)

# 4. number forms; compaction counts (after the replays below)
cases = json.loads((HERE / "checks" / "float_cases.json").read_text("utf-8"))
bad = [c[0] for c in cases if tools.args_as_json_str(c[0]) != c[1]]
ok(f"pydantic_core.to_json on {len(cases)} argument texts", not bad, f"differ: {bad[:3]}")

# 5. replays
for name in NAMES:
    rec = REF / name / "recording.jsonl"
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = run.replay(str(rec), Namespace(report=None, log=None, world=None))
    out = buf.getvalue()
    verdicts = [line for line in out.splitlines() if "IDENTICAL" in line]
    n = sum(1 for line in out.splitlines() if line.startswith("request "))
    allbytes = n > 0 and out.count("same bytes") == n
    rebuilt = "not rebuilt" not in out
    ok(f"replay {name}", code == 0 and allbytes and rebuilt, "; ".join(verdicts) + ("" if rebuilt else "; some texts read from the recording"))
    due = json.loads((REF / name / "meta.json").read_text("utf-8"))["due_chars"]
    counted = run.LAST[0].settings.trigger.counted
    ok(f"compaction trigger counts ({name}, {len(due)} requests)", counted == due, f"{counted} vs {due}" if counted != due else "")


# 6. one byte changed: in a request, and in a cell's raw output
def tampered(name: str, fn) -> str:
    with tempfile.TemporaryDirectory() as d:
        for f in ("recording.jsonl", "world.jsonl"):
            text = (REF / name / f).read_text("utf-8")
            (Path(d) / f).write_text(fn(f, text), "utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = run.replay(str(Path(d) / "recording.jsonl"), Namespace(report=None, log=None, world=None))
    return ("FAILED " if code else "PASSED ") + buf.getvalue()


def in_request(f: str, text: str) -> str:
    if f != "recording.jsonl":
        return text
    lines = text.split("\n")
    e = json.loads(lines[2])
    i = e["req_text"].index("Click Button Task")
    e["req_text"] = e["req_text"][:i] + "Klick" + e["req_text"][i + 5:]
    lines[2] = json.dumps(e, ensure_ascii=False)
    return "\n".join(lines)


def in_cell(f: str, text: str) -> str:
    return text.replace("'h': 720", "'h': 721", 1) if f == "world.jsonl" else text


out = tampered("main", in_request)
ok("a one-byte change in a request is caught", out.startswith("FAILED") and "NOT TOKEN-IDENTICAL" in out
   and "NOT WIRE-IDENTICAL" in out)
out = tampered("main", in_cell)
ok("a one-byte change in a cell's raw output is caught", out.startswith("FAILED") and "NOT TOKEN-IDENTICAL" in out)

print("ALL OK" if not fails else f"FAILED: {', '.join(fails)}")
sys.exit(1 if fails else 0)
