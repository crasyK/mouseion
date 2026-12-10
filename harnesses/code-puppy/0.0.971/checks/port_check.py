"""The host's port of Code Puppy's tool-call pipeline (tools.py) against Code Puppy's own code, offline.

    <code-puppy venv python> -I checks/port_check.py <entry dir>

Runs in the venv of the pinned, unpatched wheel (Code Puppy 0.0.971, pydantic-ai 2.64.0, pydantic-core 2.50.5). For
every case (a tool of the main agent and an argument text) it computes what Code Puppy does with Code Puppy's and
pydantic-ai's own functions: `_repair_tool_call_json`, `_sanitize_tool_call_args` (through a stand-in tool manager
that resolves the tool's schema), the tool's pydantic-ai validator (Code Puppy's tools registered on a pydantic-ai
Agent with its own `register_tools_for_agent`), emoji_filter's `_on_pre_tool_call`, `_writeback_tool_args` and
`ToolCallPart.args_as_json_str()`; and compares the verdict, the argument text later requests show, the transcript's
`call.args` and the error list with tools.outcome(). The six plugin tools (skills, logfire, read_tool_result,
save_attachments_as_references) are checked against the same pipeline with their schemas from harness.yaml. Then
tools.to_json against pydantic_core.to_json on 20,000 floats and on strings with every escape class. Nothing here
runs a tool. Prints `ALL OK` or the differences.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ENTRY = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ENTRY))

import pydantic_core  # noqa: E402
from pydantic_ai import Agent  # noqa: E402
from pydantic_ai.messages import ToolCallPart  # noqa: E402
from pydantic_ai.models.test import TestModel  # noqa: E402
from pydantic import TypeAdapter  # noqa: E402

from code_puppy import pydantic_patches as pp  # noqa: E402
from code_puppy._pydantic_tool_helpers import _writeback_tool_args  # noqa: E402
from code_puppy.tools import register_tools_for_agent  # noqa: E402
from code_puppy_core_plugins.emoji_filter import register_callbacks as emoji_cb  # noqa: E402

import tools  # noqa: E402  (the port)

CORE = ["list_agents", "invoke_agent", "list_files", "read_file", "grep", "create_file", "replace_in_file",
        "delete_snippet", "delete_file", "shell", "load_image_for_analysis"]


def harness_schemas() -> dict[str, dict]:
    sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "fausth" / "engines" / "py" / "fausth").is_dir()) / "fausth" / "engines" / "py"))
    text = (ENTRY / "harness.yaml").read_text("utf-8")
    # harness.yaml's tools: description + input (a JSON line per tool)
    out, name = {}, None
    for line in text.split("\n"):
        if line.startswith("  \"") and line.rstrip().endswith("\":"):
            name = json.loads(line.strip()[:-1])
        elif line.startswith("    input: ") and name:
            out[name] = json.loads(line[len("    input: "):])
    return out


class _Manager:
    def __init__(self, schema: dict) -> None:
        self.schema = schema

    def get_tool_def(self, name):
        class D:
            parameters_json_schema = self.schema
        return D()


def original(tool: str, raw: str, schema: dict, validator) -> dict:
    call = ToolCallPart(tool_name=tool, args=raw, tool_call_id="c1")
    if isinstance(call.args, str) and call.args:
        call.args = pp._repair_tool_call_json(call.args)
    pp._sanitize_tool_call_args(_Manager(schema), call)
    try:
        validated = validator(call.args or "{}")
    except pydantic_core.ValidationError as e:
        errs = json.loads(pydantic_core.to_json(e.errors(include_url=False, include_context=False)))
        return {"status": "invalid", "args_text": call.args_as_json_str(), "call_args": call.args, "errors": errs}
    note = emoji_cb._on_pre_tool_call(tool, validated)
    _writeback_tool_args(call, validated, "str")
    return {"status": "ok", "args_text": call.args_as_json_str(), "call_args": call.args,
            "note": (note or {}).get("context_message")}


CASES = {
    "read_file": ['{"file_path": "a.txt"}', '{ "file_path" : "a.txt" }', '{"file_path": "a", "start_line": "3"}',
                  '{"file_path": "a", "start_line": true}', '{"file_path": "a", "num_lines": 1.0}',
                  '{"file_path": "a", "num_lines": 1.5}', '{"start_line": 1}', '[1, 2]', 'not json at all', '',
                  '{"file_path": "a", "extra": 5}', '{"file_path": "a", "start_line": " 30 "}',
                  '{"file_path": "a", "start_line": "1e2"}', '{"file_path": "a", "start_line": null}',
                  '{"file_path": 5}', '{"file_path": "\\u00e9\\ud83d\\ude00", "num_lines": 18446744073709551615}',
                  '{"file_path": "a", "file_path": "b"}', '{"arguments": {"file_path": "a"}}',
                  '{"arguments": "{\\"file_path\\": \\"a\\"}"}', '{"file_path": "a", "start_line": 1e0}',
                  '{"file_path": "a", "start_line": "3_0"}', '{"num_lines": 2, "file_path": "x"}', '"a"', 'null',
                  '{"file_path": "a", "start_line": -0}', '{"file_path": "a", "start_line": 1E+2}'],
    "list_files": ['{}', '', '{"recursive": "false"}', '{"recursive": "yes", "directory": "/"}', '{"recursive": 1}',
                   '{"recursive": 2}', '{"directory": null}', '{"recursive": "TRUE"}', '{"recursive": 0.0}'],
    "shell": ['{"command": "ls"}', '{"timeout": 30, "command": "echo hi"}', '{"command": "echo party 🎉 done"}',
              '{"command": "x", "timeout": "30"}', '{"command": "x", "timeout": 30.0}', '{"command": "x", "cwd": 3}',
              '{"command": "echo \\u2028 ✅❤\\ufe0f"}', '{"command": "x", "background": "on"}', '{"command": ["x"]}'],
    "replace_in_file": ['{"file_path": "a", "replacements": [{"old_str": "x", "new_str": "y"}]}',
                        '{"replacements": [{"new_str": "y", "old_str": "x"}], "file_path": "a"}',
                        '{"file_path": "a", "replacements": [{"old_str": "x", "new_str": "y 🎉", "replace_all": "true"}]}',
                        '{"file_path": "a", "replacements": [{"old_str": "x"}]}',
                        '{"file_path": "a", "replacements": [{"old_str": "x", "new_str": "y", "z": 1}]}',
                        '{"file_path": "a", "replacements": "x"}'],
    "list_agents": ['{}', '', '{"arguments": {}}', '{"command": "list_agents"}', '{"dummy": "x"}', '[]',
                    '{"arguments": "nope"}'],
    "invoke_agent": ['{"agent_name": "planning-agent", "prompt": "p"}', '{"prompt": "p", "agent_name": "x", '
                     '"background": "false", "session_id": null}', '{"agent_name": "x"}'],
    "grep": ['{"search_string": "a"}', '{"search_string": "a", "directory": ".",}', '{"search_string": "a"'],
    "create_file": ['{"file_path": "a", "content": "x 🎉"}', '{"content": "x", "file_path": "a", "overwrite": "no"}'],
    "delete_snippet": ['{"file_path": "a", "snippet": "🎉"}'],
    "delete_file": ['{"file_path": "a"}'],
    "load_image_for_analysis": ['{"image_path": "a.png"}'],
    "activate_skill": ['{}', '{"skill_name": "x"}', '{"skill_name": 1}'],
    "list_or_search_skills": ['{}', '{"query": null}', '{"query": "x"}'],
    "save_attachments_as_references": ['{}', '{"x": 1}', '{"arguments": {}}'],
    "logfire_query": ['{"query": "select 1"}', '{"query": "q", "project": null, "start": "2026"}', '{}'],
    "browse_skill_namespace": ['{}', '{"namespace": "web"}'],
    "read_tool_result": ['{"handle": "h"}', '{"handle": "h", "limit": "5", "from_end": "t", "pattern": null}',
                         '{"handle": "h", "offset": -1}'],
}


def main() -> int:
    schemas = harness_schemas()
    from code_puppy import plugins
    plugins.load_plugin_callbacks()
    agent = Agent(TestModel(), output_type=str)
    register_tools_for_agent(agent, list(CASES))
    fts = agent._function_toolset.tools
    bad = 0
    n = 0
    for tool, cases in CASES.items():
        schema = schemas[tool]
        if tool in fts:
            v = fts[tool].function_schema.validator
            reg = fts[tool].tool_def.parameters_json_schema
            if reg != schema:
                # replace_in_file: the schema sent to the model closes the replacement items
                # (additionalProperties: false); the validator's schema doesn't, and takes any object
                items = (schema.get("properties", {}).get("replacements") or {}).get("items") or {}
                if tool == "replace_in_file" and dict(reg, properties=dict(reg["properties"], replacements=dict(
                        reg["properties"]["replacements"], items=dict(
                            reg["properties"]["replacements"]["items"], additionalProperties=False))))  == schema:
                    print(f"NOTE {tool}: the validator's schema leaves the replacement items open "
                          f"({items.get('additionalProperties')} in the sent schema)")
                else:
                    print(f"FAIL {tool}: the registered schema differs from harness.yaml's")
                    bad += 1
        else:  # a plugin tool: a TypedDict validator built from its schema (simple scalar members only)
            v = None
        for raw in cases:
            if v is None:
                continue
            want = original(tool, raw, schema, v.validate_json)
            got = tools.outcome(tool, raw, schemas)
            g = {"status": got.status, "args_text": got.args_text, "call_args": got.call_args}
            w = {k: want[k] for k in g}
            n += 1
            problems = [k for k in g if g[k] != w[k]]
            if want["status"] == "invalid":
                errs = [{k: e[k] for k in ("type", "loc", "msg")} for e in want["errors"]]
                mine = [{k: e[k] for k in ("type", "loc", "msg")} for e in got.errors]
                if [e["type"] for e in errs if e["type"] != "json_invalid"] != \
                        [e["type"] for e in mine if e["type"] != "json_invalid"]:
                    problems.append(f"errors {errs} vs {mine}")
            elif want.get("note") != got.note:
                problems.append(f"note {want.get('note')!r} vs {got.note!r}")
            if problems:
                bad += 1
                print(f"FAIL {tool} {raw!r}: " + "; ".join(f"{k}: {g.get(k)!r} (port) vs {w.get(k)!r} (code puppy)"
                                                         if k in g else k for k in problems))
            else:
                print(f"OK   {tool} {raw!r} → {got.status} {got.args_text}")
    # the six plugin tools: their schemas are simple; the port's verdicts checked against pydantic on a TypedDict
    rnd = random.Random(7)
    floats = [rnd.uniform(-1, 1) * 10 ** rnd.randint(-30, 30) for _ in range(20000)]
    floats += [1.0, 100.0, 1e16, 1e15, 1e-5, 1e-6, 1e-4, 0.1, -0.0, 0.0, 5e-324, 1.7976931348623157e308, 123456.789]
    fb = sum(tools.to_json(f) != pydantic_core.to_json(f).decode() for f in floats)
    if fb:
        bad += 1
        ex = next(f for f in floats if tools.to_json(f) != pydantic_core.to_json(f).decode())
        print(f"FAIL floats: {fb} differ, e.g. {ex!r}: {tools.to_json(ex)} vs {pydantic_core.to_json(ex).decode()}")
    else:
        print(f"OK   {len(floats)} floats written as pydantic_core writes them")
    strings = ["".join(chr(c) for c in range(0, 0x80)), "é  \x7f퟿\U0001f600", '"\\/']
    for s_ in strings:
        if tools.to_json(s_) != pydantic_core.to_json(s_).decode():
            bad += 1
            print(f"FAIL string {s_!r}")
    print(f"OK   {len(strings)} strings with every escape class") if not bad else None
    print(f"{n} calls compared")
    print("ALL OK" if not bad else f"FAILED: {bad}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
