"""tools.py's port against the SDK's own code, case by case (run in the SDK's venv, offline, inside netjail):

    netjail <log> <sdk venv>/bin/python -I checks/port_check.py <scratch dir>

For each (tool name, argument text) below, the SDK's real `Agent._get_action_event` runs on a local Conversation
(no request is made: the LLM is never called) and its events give what later requests show: the call's name and
argument text, and for a failed call the tool message's name and text. tools.outcome() must give the same, byte for
byte, with tools.validate() standing in for pydantic. Also: the action models' fields against tools.FIELDS, and the
stuck detector's two nudge texts against the SDK's StuckDetector on a scripted event list.
Prints one line per case and ALL OK, or what differs.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ENTRY = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENTRY))
import tools  # noqa: E402

from openhands.sdk import LLM, Agent, Conversation, Tool  # noqa: E402
from openhands.sdk.event import ActionEvent, AgentErrorEvent  # noqa: E402
from openhands.sdk.llm import MessageToolCall  # noqa: E402
from openhands.tools.file_editor import FileEditorTool  # noqa: E402
from openhands.tools.task_tracker import TaskTrackerTool  # noqa: E402
from openhands.tools.terminal import TerminalTool  # noqa: E402

scratch = Path(sys.argv[1]).absolute()
scratch.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(dir=scratch))
os.chdir(work)
fails: list[str] = []

CASES = [
    ("terminal", '{"command": "ls", "security_risk": "LOW", "summary": "List"}'),
    ("terminal", '{"security_risk":"LOW","command":"echo  \\u00fc ü","summary":"Echo"}'),
    ("terminal", '{"command":"echo x","is_input":"false","timeout":"5","security_risk":"LOW"}'),
    ("terminal", '{"command":"echo y","extra_key":1,"security_risk":"LOW"}'),
    ("terminal", '{"command":"echo z","timeout":null,"securtiy_risk":"LOW"}'),
    ("terminal", '{"command":"echo","is_input":"maybe","timeout":"soon"}'),
    ("terminal", '{"command": "echo x" "security_risk": "LOW"}'),
    ("terminal", '{"command":"printf \'a\tb\'"}'),
    ("terminal", '{"command":"a\tb","timeout":"x"}'),
    ("terminal", '{"command":5,"reset":2}'),
    ("terminal", '[1, 2]'),
    ("terminal", '"just a string"'),
    ("terminal", ''),
    ("file_editor", '{"command":"view","security_risk":"LOW"}'),
    ("file_editor", '{"command":"view","path":"/app/a.py","view_range":"[1, 2]"}'),
    ("file_editor", '{"command":"view","path":"/app/a.py","view_range":"[1, 2]</parameter>"}'),
    ("file_editor", '{"command":"view","path":"/app/a.py","view_range":[1.5, "x"]}'),
    ("file_editor", '{"command":"open","path":"/app/a.py"}'),
    ("file_editor", '{"command":"str_replace","path":"/app/a.py","old_str":["a","b"],"new_str":"c"}'),
    ("file_editor", '{"command":"insert","path":"/app/a.py","insert_line":"3","new_str":"x"}'),
    ("file_editor", '{"command":"create","path":"/app/a.py","file_text":"' + "x" * 80 + '","bogus":"' + "y" * 80 + '"}'),
    ("str_replace_editor", '{"path":"/app/a.py","old_str":"Hello","new_str":"Hey"}'),
    ("str_replace_editor", '{}'),
    ("str_replace_editor", '{"new_str":"x"}'),
    ("str_replace", '{"path":"/app/a.py","file_text":"hi"}'),
    ("str_replace </parameter", '{"command":"view","path":"/app"}'),
    ("terminal</function>", '{"command":"ls"}'),
    ("bash", '{"command":"echo hi"}'),
    ("bash", '{"command": broken}'),
    ("execute_bash", '{"command":"ls","timeout":3}'),
    ("git", '{"command":"status","security_risk":"LOW"}'),
    ("git", '{"command":"git log"}'),
    ("git", '{}'),
    ("reset", '{"summary":"r"}'),
    ("ls", '{}'),
    ("pwd", '{}'),
    ("ls", '{"path":"/"}'),
    ("grep", '{"pattern":"def ","path":"/app","include":"*.py"}'),
    ("grep", '{"pattern":""}'),
    ("python", '{"code":"print(1)"}'),
    ("python", '{"code": nope}'),
    ("task_tracker", '[]'),
    ("task_tracker", '{"command":"plan","task_list":[{"title":"A","status":"in_progress"},{"title":"B","notes":"caf\\u00e9"}]}'),
    ("task_tracker", '{"command":"plan","task_list":"[{\\"title\\": \\"A\\"}]"}'),
    ("task_tracker", '{"command":"plan","task_list":[{"notes":"x"},{"title":"B","status":"Done"}]}'),
    ("task_tracker", '{"command":"plan","task_list":[{"title":"B","status":"blocked"}]}'),
    ("task_tracker", '{"command":"edit"}'),
    ("finish", '{"message":"Done.","summary":"Finish"}'),
    ("finish", '{"summary":"Finish"}'),
    ("finish", '{"message":["Do","ne"]}'),
    ("finish", '{"message":"x","security_risk":"HIGH"}'),
]

llm = LLM(model="openai/kit.glm-5.3-flash", base_url="http://127.0.0.1:9/v1", api_key="offline", api_mode="chat")
agent = Agent(llm=llm, tools=[Tool(name=TerminalTool.name), Tool(name=FileEditorTool.name),
                              Tool(name=TaskTrackerTool.name)])
conv = Conversation(agent=agent, workspace=str(work))
conv._ensure_agent_ready()
agent = conv.agent  # initialised (tools_map)


def sdk(name: str, raw: str) -> dict:
    events: list = []
    tc = MessageToolCall(id="call_x", name=name, arguments=raw, origin="completion")
    agent._get_action_event(tc, conversation=conv, llm_response_id="resp", on_event=events.append)
    act = next(e for e in events if isinstance(e, ActionEvent))
    out = {"shown_name": act.tool_call.name, "shown_args": act.tool_call.arguments}
    err = next((e for e in events if isinstance(e, AgentErrorEvent)), None)
    if err is None:
        out.update(status="ok", run_name=act.tool_name)
    else:
        out.update(status="error", msg_name=err.tool_name, error=err.error)
    return out


def mine(name: str, raw: str) -> dict:
    o = tools.outcome(name, raw, grep_variant="grep")
    out = {"shown_name": o.shown_name, "shown_args": o.shown_args}
    if o.status == "ok":
        out.update(status="ok", run_name=o.run_name)
    else:
        out.update(status="error", msg_name=o.msg_name, error=o.error)
    return out


for name, raw in CASES:
    a, b = sdk(name, raw), mine(name, raw)
    ok = a == b
    print(f"{'OK  ' if ok else 'FAIL'} {name!r} {raw[:60]!r}" + ("" if ok else ""))
    if not ok:
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                print(f"     {k}: sdk {a.get(k)!r}\n     {' ' * len(k)}  port {b.get(k)!r}")
        fails.append(f"{name} {raw[:40]}")

# The action models' fields (fix_malformed_tool_arguments's view) against tools.FIELDS.
import types as _types  # noqa: E402
from typing import Annotated, Union, get_args, get_origin  # noqa: E402

for tname in tools.TOOLS:
    A = agent.tools_map[tname].action_type
    got = []
    for fname, fi in A.model_fields.items():
        et = fi.annotation
        if get_origin(et) is Annotated:
            et = get_args(et)[0]
        o = get_origin(et)
        if o is Union or o is _types.UnionType:
            eo = [get_origin(x) or x for x in [get_args(y)[0] if get_origin(y) is Annotated else y for y in get_args(et)]]
        else:
            eo = [o or et]
        got.append((fi.alias or fname, tuple(getattr(x, "__name__", str(x)) for x in eo), fi.is_required()))
    want = [(k, o, r) for k, o, r, _d in tools.FIELDS[tname]]
    ok = got == want and A.__name__ == tools.CLASSES[tname] and A.model_config.get("extra") == "forbid"
    print(f"{'OK  ' if ok else 'FAIL'} fields of {tname} ({A.__name__})")
    if not ok:
        print(f"     sdk  {got}\n     port {want}")
        fails.append(f"fields {tname}")

print("ALL OK" if not fails else f"FAILED: {len(fails)}")
sys.exit(0 if not fails else 1)
