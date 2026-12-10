"""fx 0.0.16's tool-side texts and rules the host needs (the tools themselves are stubs: Mouseion's runners never execute
model-chosen commands on the homeserver).

Ported from fx (Apache-2.0, Copyright 2025 Vercel, Inc.): core/tooling/tool_result_errors.zig (the failure JSON for
arguments that aren't JSON), core/agent/runtime/orchestrator.zig (normalized_terminal_request_arguments,
normalized_subagent_request_arguments, projected_read_tool_result_arguments), tools/shell/shell.zig (inferAction,
snapshotFailed), core/agent/runtime/tool_admission.zig (the batch retry states). Replay never computes a tool text:
it takes fx's own from the recording; these are for `live` and for the run-end rules.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

# ---------------------------------------------------------------- arguments that aren't JSON (tool_result_errors.zig)

_TRUNCATED = ("Tool arguments ended before the JSON was complete, so fx did not run the call. The conversation shows "
              "its arguments as {}.",
              "Reissue the complete call. Your arguments stopped after received_bytes; keep long arguments concise or "
              "split the work into smaller calls.")
_SYNTAX = ("Tool arguments were not valid JSON, so fx did not run the call. The conversation shows its arguments as {}.",
           "Reissue the call with valid JSON. Parsing failed at error_offset; escape quotes, backslashes, and newlines "
           "inside strings.")


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def malformed_text(tool: str, text: str) -> str:
    """fx's answer to a call whose argument text isn't JSON (seen: `{"action": "run", ` → truncated at 18 of 18 bytes;
    `not json` → syntax_error at offset 1). The offset is Zig's scanner's; Python's decoder position stands in for it
    (live only: replay takes fx's text from the recording)."""
    raw = text.encode()
    try:
        json.loads(text)
        truncated, offset = False, 0
    except json.JSONDecodeError as e:
        offset = len(text[:e.pos].encode())
        truncated = offset >= len(raw) or not text.strip()
    message, suggestion = _TRUNCATED if truncated else _SYNTAX
    return dumps({"error": {"type": "tool_execution_failed", "tool_name": tool, "message": message,
                            "details": {"failure": "truncated" if truncated else "syntax_error",
                                        "received_bytes": len(raw), "error_offset": len(raw) if truncated else offset},
                            "suggestion": suggestion}})


# ---------------------------------------------------------------- argument repairs before admission (hook fx-args)

# shell.zig actionFieldContract: the fields each action allows (besides `action`) and requires.
_SHELL_ACTIONS = {
    "run": ({"command", "cwd", "profile", "shell", "tty", "yield_time_ms", "timeout_ms", "reload"}, {"command"}),
    "interact": ({"session_id", "chars", "yield_time_ms"}, {"session_id"}),
    "stop": ({"session_id", "force"}, {"session_id"}),
}


def _absent(v: Any) -> bool:
    return v is None or (isinstance(v, str) and v.strip().lower() in ("", "null", "none", "undefined"))


def infer_shell_action(obj: dict[str, Any]) -> str | None:
    """shell.zig inferAction: the one action whose fields a call without `action` fits."""
    if "action" in obj:
        return None
    found = None
    for action, (allowed, required) in _SHELL_ACTIONS.items():
        if any(not _absent(v) and k not in allowed for k, v in obj.items()):
            continue
        if any(k not in obj or _absent(obj[k]) for k in required):
            continue
        if found is not None:
            return None
        found = action
    return found


def repair(tool: str, args: Any) -> tuple[Any, str] | None:
    """fx's repair of a call before admission, as (arguments, the text later requests show), or None. shell: an exact
    {"request": {…}} unwrapped, then a missing action filled in first; subagent: an exact {"request": {…}} whose action
    is run or message; read_tool_result: an exact {"request": {…}} (shown unwrapped). Written by Zig's
    std.json.Stringify: compact, fields in their order."""
    if not isinstance(args, dict):
        return None
    if tool == "shell":
        changed = False
        if len(args) == 1 and "request" in args:
            if not isinstance(args["request"], dict):
                return None
            args, changed = dict(args["request"]), True
        action = infer_shell_action(args)
        if action is not None:
            args, changed = {"action": action, **args}, True
        return (args, dumps(args)) if changed else None
    if tool in ("subagent", "read_tool_result"):
        if len(args) != 1 or not isinstance(args.get("request"), dict):
            return None
        inner = args["request"]
        if tool == "subagent" and inner.get("action") not in ("run", "message"):
            return None
        return inner, dumps(inner)
    return None


# ---------------------------------------------------------------- the run-end rules after a batch (tool_admission.zig)

def shell_failed(text: str) -> bool:
    """Whether a shell result is a failure (shell.zig snapshotFailed; a failure JSON from the tool layer): an
    incomplete output, a nonzero exit, a signal, an indeterminate end, a lost or stopped process."""
    try:
        v = json.loads(text)
    except ValueError:
        return False
    if not isinstance(v, dict):
        return False
    if isinstance(v.get("error"), dict) and v["error"].get("type") == "tool_execution_failed":
        return True
    if "state" not in v:
        return False
    if v.get("output_incomplete") is True:
        return True
    if v["state"] == "running":
        return False
    if v["state"] != "completed":
        return True
    return (v.get("exit_code") not in (None, 0)) or v.get("signal") is not None or v.get("termination_indeterminate") is True


def failure_digest(arguments_text: str) -> str:
    """ShellExecutionFailureRetryState: sha256("fx.shell-execution-failure.v1\\0" + the call's stored arguments)."""
    return hashlib.sha256(b"fx.shell-execution-failure.v1\x00" + arguments_text.encode()).hexdigest()


class BatchRules:
    """fx's repeated shell failure stop after a batch of tool calls (orchestrator.zig, after the batch; per turn): a
    shell call that failed with the same stored arguments as a failed shell call of the previous batch ("Repeated
    identical shell failures stopped the tool loop."). fx then ends the turn: no further request. (Its other stop,
    three batches in a row of malformed arguments, is the file's end rule `fx-malformed-stop`, Fausth 0.7.4.)"""

    def __init__(self) -> None:
        self.previous: set[str] = set()
        self.current: set[str] = set()
        self.stop_after_batch = False
        self.batch_open = False

    def begin(self, calls: list[dict[str, Any]]) -> None:
        """A reply's calls."""
        self.batch_open = bool(calls)
        self.current = set()
        self.stop_after_batch = False

    def shell_result(self, arguments_text: str, text: str) -> None:
        if not shell_failed(text):
            return
        d = failure_digest(arguments_text)
        self.current.add(d)
        if d in self.previous:
            self.stop_after_batch = True

    def finish(self) -> str:
        """At the end of a batch (before fx's next request): the stop's notice, or ""."""
        if not self.batch_open:
            return ""
        self.batch_open = False
        if self.stop_after_batch:
            return "Repeated identical shell failures stopped the tool loop."
        self.previous, self.current = self.current, set()
        return ""


# ---------------------------------------------------------------- the tools themselves (stubs)

def run_tool(tool: str, args: Any) -> str:
    raise RuntimeError("Mouseion's bare runner does not execute model-chosen tools (tools.py)")
