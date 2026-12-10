"""SWE-agent's three tools and the checks around them, as SWE-agent main 3ea751c runs them under Harbor 0.27.0
(config/default.yaml; research/swe-agent-versions/tool-results.md, request-assembly.md §4).

Ported from SWE-agent (MIT License, Copyright (c) 2024 John Yang, Carlos E. Jimenez, Alexander Wettig, Shunyu Yao,
Karthik Narasimhan, Ofir Press; full notice in NOTES.md): sweagent/tools/parsing.py (FunctionCallingParser),
sweagent/tools/tools.py (ToolFilterConfig, should_block_action), sweagent/tools/commands.py and utils.py (how a call
becomes a command line), sweagent/agent/agents.py (the observation templates). checks/port_check.py compares this port
with SWE-agent's own code.

Every tool is a shell command typed into one persistent bash session (SWE-ReX). `run_command` is a stub that refuses:
Mouseion's runners never execute model-chosen commands. A real environment implements it as `communicate` does
(30-s limit, Ctrl-C on a timeout, no exit code reported) and `observation` renders what it printed.
"""
from __future__ import annotations

import json
import re
import shlex
from itertools import permutations
from typing import Any

from jinja2 import Template

# ---------------------------------------------------------------- the commands (tools/*/config.yaml, BASH_COMMAND)

# name -> (signature, [(argument, required, argument_format)], quote string values)
COMMANDS: dict[str, tuple[str, list[tuple[str, bool, str]], bool]] = {
    "bash": ("<command>", [("command", True, "{{value}}")], False),
    "str_replace_editor": (
        "str_replace_editor <command> <path> [<file_text>] [<view_range>] [<old_str>] [<new_str>] [<insert_line>]\n",
        [("command", True, "{{value}}"), ("path", True, "{{value}}"),
         ("file_text", False, "--file_text {{value}}"), ("old_str", False, "--old_str {{value}}"),
         ("new_str", False, "--new_str {{value}}"), ("insert_line", False, "--insert_line {{value}}"),
         ("view_range", False, "--view_range {{value|join(' ')}}")],
        True),
    "submit": ("submit", [], False),
}
_ARG = re.compile(r"\[?<([a-zA-Z0-9_-]+)>\]?")

# ---------------------------------------------------------------- texts (code defaults and default.yaml)

NEXT_STEP_TEMPLATE = "OBSERVATION:\n{{observation}}"
NEXT_STEP_NO_OUTPUT_TEMPLATE = "Your command ran successfully and did not produce any output."
TRUNCATED_TEMPLATE = (
    "Observation: {{observation[:max_observation_length]}}<response clipped>"
    "<NOTE>Observations should not exceeded {{max_observation_length}} characters. "
    "{{elided_chars}} characters were elided. Please try a different command that produces less output "
    "or use head/tail/grep/redirect the output to a file. Do not use interactive pagers.</NOTE>")
MAX_OBSERVATION_LENGTH = 100_000
TIMEOUT_TEMPLATE = (
    "The command '{{command}}' was cancelled because it took more than {{timeout}} seconds. "
    "Please try a different command that completes more quickly. "
    "Note: A common source of this error is if the command is interactive or requires user input "
    "(it is impossible to receive user input in the current environment, so the command will never complete).")
EXECUTION_TIMEOUT = 30
SUBMISSION_MARK = "<<SWE_AGENT_SUBMISSION>>"


def render(template: str, **values: Any) -> str:
    """SWE-agent renders every template so: jinja2.Template(t).render(...) (undefined names render as "")."""
    return Template(template).render(**values)


def observation(output: str) -> str:
    """The tool message for what a command printed (DefaultAgent.add_step_to_history)."""
    if output.strip() == "":
        return render(NEXT_STEP_NO_OUTPUT_TEMPLATE, observation=output)
    if len(output) > MAX_OBSERVATION_LENGTH:
        return render(TRUNCATED_TEMPLATE, observation=output, max_observation_length=MAX_OBSERVATION_LENGTH,
                      elided_chars=len(output) - MAX_OBSERVATION_LENGTH)
    return render(NEXT_STEP_TEMPLATE, observation=output)


def timeout_output(command: str) -> str:
    """What a command that ran past 30 s 'printed' (handle_action: the session is interrupted)."""
    return render(TIMEOUT_TEMPLATE, timeout=EXECUTION_TIMEOUT, command=command)


def is_timeout(observation_text: str) -> bool:
    """Whether a tool message is the cancel text of a timed-out command."""
    return (observation_text.startswith("OBSERVATION:\nThe command '")
            and f"' was cancelled because it took more than {EXECUTION_TIMEOUT} seconds. " in observation_text)


# ---------------------------------------------------------------- parsing a reply (FunctionCallingParser)

class FormatError(Exception):
    def __init__(self, message: str, error_code: str, names: list[str] | None = None) -> None:
        super().__init__(message)
        self.message, self.error_code, self.names = message, error_code, names or []


class FatalReply(Exception):
    """A reply SWE-agent's parser fails on with another exception (arguments that are JSON but not an object, or not
    text): forward_with_handling's catch-all, `exit_error`; the run ends after the reply."""


def _quote(value: Any, tool: str) -> Any:
    if isinstance(value, str):
        return shlex.quote(value) if COMMANDS[tool][2] else value
    return "" if value is None else value


def action_of(tool: str, values: dict[str, Any]) -> str:
    """The command line a parsed call becomes (_parse_tool_call's last lines)."""
    signature, args, _ = COMMANDS[tool]
    formatted = {name: render(fmt, value=_quote(values[name], tool)) if name in values else ""
                 for name, _req, fmt in args}
    return _ARG.sub(r"{\1}", signature).format(**formatted).strip()


def parse_reply(tool_calls: list[dict[str, Any]]) -> tuple[str, str]:
    """FunctionCallingParser.__call__ on LiteLLM's tool calls: (tool, action) of the one call, or FormatError /
    FatalReply."""
    if len(tool_calls) != 1:
        raise FormatError("", "missing" if not tool_calls else "multiple")
    fn = tool_calls[0].get("function") or {}
    name = fn.get("name")
    if name not in COMMANDS:
        raise FormatError(f"Command '{name}' not found in list of available commands.", "invalid_command")
    raw = fn.get("arguments")
    if isinstance(raw, dict):
        values: Any = raw
    else:
        if not isinstance(raw, (str, bytes, bytearray)):
            raise FatalReply(f"TypeError: the JSON object must be str, bytes or bytearray, not {type(raw).__name__}")
        try:
            values = json.loads(raw)
        except json.JSONDecodeError:
            raise FormatError("Tool call arguments are not valid JSON.", "invalid_json") from None
    if not isinstance(values, dict):
        raise FatalReply(f"AttributeError: '{type(values).__name__}' object has no attribute 'keys'")
    args = COMMANDS[name][1]
    missing = [a for a, req, _ in args if req and a not in values]
    if missing:
        # a Python set joined: the order depends on the process's string hashing (PYTHONHASHSEED)
        raise FormatError("Required argument(s) missing: " + ", ".join(missing), "missing_arg", missing)
    extra = [k for k in values if k not in {a for a, _r, _f in args}]
    if extra:
        raise FormatError("Unexpected argument(s): " + ", ".join(extra), "unexpected_arg", extra)
    return name, action_of(name, values)


def format_error_texts(template: str, err: FormatError) -> list[str]:
    """The re-ask text for a format error; several when it names two or more arguments (one per order a set may give
    them in, at most 720), the first in the order the arguments were declared or sent."""
    if len(err.names) < 2 or len(err.names) > 6:
        return [render(template, error_code=err.error_code, exception_message=err.message)]
    head = err.message.split(": ", 1)[0] + ": "
    return [render(template, error_code=err.error_code, exception_message=head + ", ".join(p))
            for p in permutations(err.names)]


# ---------------------------------------------------------------- the blocklist (ToolFilterConfig defaults)

def should_block(action: str, blocklist: list[str], standalone: list[str], unless: dict[str, str]) -> bool:
    action = action.strip()
    if not action:
        return False
    if any(action.startswith(f) for f in blocklist):
        return True
    if action in standalone:
        return True
    name = action.split()[0]
    return name in unless and not re.search(unless[name], action)


# ---------------------------------------------------------------- the environment (never run here)

def run_command(command: str) -> str:
    raise RuntimeError("Mouseion's bare runner does not execute model-chosen commands (tools.py)")


def bash_syntax(command: str) -> tuple[str, str] | None:
    """SWE-ReX's `bash -n` check (swerex/runtime/local.py _check_bash_command): (stdout, stderr) when the command has a
    syntax error. Runs in the task's container, before the command; never here."""
    raise RuntimeError("Mouseion's bare runner does not check model-chosen commands with bash (tools.py)")
