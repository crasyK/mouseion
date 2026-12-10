"""OpenHands SDK 1.64.1's host-side pieces for the rebuild: its tool-call pipeline (parse, alias, repair, validate:
what decides a call's name, argument text and error text), its stuck detector, and the stub tools.

Ported from openhands-sdk 1.64.1 (MIT License, Copyright (c) 2026 OpenHands contributors; notice in harness.yaml):
openhands/sdk/agent/utils.py (sanitize_json_control_chars, parse_tool_call_arguments, normalize_tool_call,
fix_malformed_tool_arguments), agent/agent.py (_get_action_event, _emit_tool_error), the action models of
openhands-tools (TerminalAction, FileEditorAction, TaskTrackerAction, FinishAction: their fields, `extra="forbid"`),
conversation/stuck_detector.py. Stdlib only, Python 3.12+ (the static check runs `port_check.py` against the SDK's
own functions in the SDK's venv).

The SDK validates with pydantic; `validate()` reproduces pydantic 2.14's messages for the errors these four models can
raise (missing, extra_forbidden, literal_error, the type and parsing errors of str, bool, float, int, list). A replay
takes every error text from the recording instead; `validate()` decides only live runs and is checked by port_check.py.
"""
from __future__ import annotations

import json
import math
import re
import shlex
import textwrap
from dataclasses import dataclass, field
from typing import Any

TOOLS = ["terminal", "file_editor", "task_tracker", "finish"]
ALIASES = {"bash": "terminal", "command": "terminal", "execute": "terminal", "execute_bash": "terminal",
           "git": "terminal", "reset": "terminal", "str_replace": "file_editor", "str_replace_editor": "file_editor"}
PREFIX_ALIASES = frozenset({"reset", "git"})
SHELL_FALLBACK = frozenset({"find", "git", "ls", "pwd"})
SECURITY_RISK_TYPOS = ("security_rort", "securtiy_risk", "security_riks")  # a set in the SDK: iteration order
ERROR_HEADER = "[An error occurred during execution.]\n"
PYDANTIC_URL = "https://errors.pydantic.dev/2.14/v/"

# The action models' fields in declaration order: (name, origins as fix_malformed_tool_arguments sees them, required,
# default). Dumped from the 1.64.1 models (checks/port_check.py compares).
FIELDS: dict[str, list[tuple[str, tuple[str, ...], bool, Any]]] = {
    "terminal": [("command", ("str",), True, None), ("is_input", ("bool",), False, False),
                 ("timeout", ("float", "NoneType"), False, None), ("reset", ("bool",), False, False)],
    "file_editor": [("command", ("Literal",), True, None), ("path", ("str",), True, None),
                    ("file_text", ("str", "NoneType"), False, None), ("old_str", ("str", "NoneType"), False, None),
                    ("new_str", ("str", "NoneType"), False, None), ("insert_line", ("int", "NoneType"), False, None),
                    ("view_range", ("list", "NoneType"), False, None)],
    "task_tracker": [("command", ("Literal",), False, "view"), ("task_list", ("list",), False, [])],
    "finish": [("message", ("str",), True, None)],
}
CLASSES = {"terminal": "TerminalAction", "file_editor": "FileEditorAction", "task_tracker": "TaskTrackerAction",
           "finish": "FinishAction"}
LITERALS = {("file_editor", "command"): ("view", "create", "str_replace", "insert", "undo_edit"),
            ("task_tracker", "command"): ("view", "plan")}
TASK_STATUS = ("todo", "in_progress", "done")


# ---------------------------------------------------------------- parse, alias, repair (agent/utils.py)

_CONTROL = re.compile(r"[\x00-\x1f]")
_CTRL = {0x08: "\\b", 0x09: "\\t", 0x0A: "\\n", 0x0C: "\\f", 0x0D: "\\r"}


def sanitize_json_control_chars(raw: str) -> str:
    return _CONTROL.sub(lambda m: _CTRL.get(ord(m.group(0)), f"\\u{ord(m.group(0)):04x}"), raw)


def _normalize_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
    normalized = arguments.copy()
    for typo in SECURITY_RISK_TYPOS:
        if typo in normalized:
            normalized["security_risk"] = normalized.pop(typo)
            break
    return {k: v for k, v in normalized.items() if v is not None}


def parse_tool_call_arguments(raw: str) -> dict[str, Any]:
    """Raises json.JSONDecodeError (a ValueError) when even the sanitised text doesn't parse."""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = json.loads(sanitize_json_control_chars(raw))
    return _normalize_arguments(parsed if isinstance(parsed, dict) else {})


_NAME_BASE = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_]*)")


def _name_base(name: str) -> str:
    m = _NAME_BASE.match(name)
    return m.group(1) if m else name


def _infer_file_editor_command(arguments: dict[str, Any]) -> str | None:
    if "command" in arguments:
        return None
    for key, cmd in (("old_str", "str_replace"), ("insert_line", "insert"), ("file_text", "create"), ("path", "view")):
        if key in arguments:
            return cmd
    return None


_FE_HINTS = frozenset({"old_str", "new_str", "insert_line", "file_text", "path", "view_range"})

_GREP_FALLBACK_SCRIPT = textwrap.dedent(
    """
    import fnmatch
    import pathlib
    import re
    import sys

    pattern = sys.argv[1]
    root = pathlib.Path(sys.argv[2])
    include = sys.argv[3] if len(sys.argv) > 3 else None
    regex = re.compile(pattern, re.IGNORECASE)

    if root.is_file():
        candidates = [root]
    else:
        candidates = []
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            try:
                relative_parts = path.relative_to(root).parts
            except ValueError:
                relative_parts = (path.name,)
            if any(part.startswith(".") for part in relative_parts[:-1]):
                continue
            if include:
                if not fnmatch.fnmatch(path.name, include):
                    continue
            elif path.name.startswith("."):
                continue
            candidates.append(path)
        candidates.sort(key=lambda candidate: candidate.stat().st_mtime, reverse=True)

    for path in candidates:
        if root.is_file():
            if include and not fnmatch.fnmatch(path.name, include):
                continue
            if not include and path.name.startswith("."):
                continue
        try:
            with path.open(encoding="utf-8", errors="ignore") as handle:
                for line_number, line in enumerate(handle, start=1):
                    if regex.search(line):
                        sys.stdout.write(f"{path}:{line_number}:{line}")
        except OSError:
            continue
    """
).strip()


def grep_command(arguments: dict[str, Any], variant: str) -> str | None:
    """_build_grep_terminal_command. `variant` is what the container has: "rg", "grep" or "python" (the SDK asks
    shutil.which in the container; a replay tries each against the recording)."""
    pattern = arguments.get("pattern")
    if not isinstance(pattern, str) or not pattern.strip():
        return None
    path = arguments.get("path")
    search_path = path if isinstance(path, str) and path.strip() else "."
    include = arguments.get("include")
    inc = include if isinstance(include, str) and include.strip() else None
    if variant == "rg":
        parts = ["rg", "-n", "-i", pattern, search_path, "--sortr=modified"] + (["-g", inc] if inc else [])
    elif variant == "grep":
        parts = ["grep", "-R", "-I", "-n", "-i", pattern, search_path] + ([f"--include={inc}"] if inc else [])
    else:
        parts = ["python", "-c", f"exec({_GREP_FALLBACK_SCRIPT!r})", pattern, search_path] + ([inc] if inc else [])
    return shlex.join(parts)


def normalize_tool_call(tool_name: str, arguments: dict[str, Any], available: list[str],
                        grep_variant: str = "grep") -> tuple[str, dict[str, Any]]:
    name, args = tool_name, arguments.copy()
    if tool_name not in available:
        base = _name_base(tool_name)
        target = ALIASES.get(base)
        if base != tool_name and base in available:
            name = base
        elif target and target in available:
            name = target
            if target == "terminal" and base in PREFIX_ALIASES:
                original = arguments.get("command")
                args = {k: v for k, v in arguments.items() if k in {"security_risk", "summary"}}
                if not original:
                    args["command"] = base
                elif str(original).split(maxsplit=1)[:1] == [base]:
                    args["command"] = original
                else:
                    args["command"] = f"{base} {original}"
        elif "terminal" in available:
            if tool_name == "grep":
                command = grep_command(args, grep_variant)
            elif args or tool_name not in SHELL_FALLBACK:
                command = None
            else:
                command = tool_name
            if command is not None:
                name = "terminal"
                args = {k: v for k, v in args.items() if k in {"security_risk", "summary"}}
                args["command"] = command
    if name == "file_editor":
        inferred = _infer_file_editor_command(args)
        if inferred is not None:
            args = {"command": inferred, **args}
        elif not args or ("command" not in args and not any(k in args for k in _FE_HINTS)):
            raise ValueError(
                f"Cannot infer 'command' for tool '{name}' from empty arguments {args!r}. Expected one of: "
                "str_replace, insert, create, view with appropriate arguments (e.g., old_str for str_replace, "
                "path for view).")
    return name, args


def fix_malformed_tool_arguments(arguments: dict[str, Any], tool: str) -> dict[str, Any]:
    fixed = arguments.copy()
    for key, origins, _req, _default in FIELDS[tool]:
        if key not in fixed:
            continue
        value = fixed[key]
        if (isinstance(value, list) and "str" in origins and not any(o in ("list", "dict") for o in origins)
                and all(isinstance(p, str) for p in value)):
            fixed[key] = "".join(value)
            continue
        if not isinstance(value, str) or not any(o in ("list", "dict") for o in origins):
            continue
        try:
            parsed = json.loads(value, strict=False)
            if isinstance(parsed, (list, dict)):
                fixed[key] = parsed
        except ValueError:
            for end in ("}", "]"):
                idx = value.rfind(end)
                if idx == -1:
                    continue
                try:
                    parsed = json.loads(value[:idx + 1], strict=False)
                except ValueError:
                    continue
                if isinstance(parsed, (list, dict)):
                    fixed[key] = parsed
                    break
    return fixed


# ---------------------------------------------------------------- validation (pydantic 2.14's words)

def _type_name(v: Any) -> str:
    return {bool: "bool", int: "int", float: "float", str: "str", list: "list", dict: "dict",
            type(None): "NoneType"}[type(v)]


def _repr(v: Any) -> str:
    """pydantic_core's input_value: Python repr, cut to 50 characters with `...` in the middle."""
    r = repr(v)
    if len(r) > 50:
        r = r[:25] + "..." + r[-24:]
    return r


def _err(loc: str, msg: str, typ: str, value: Any) -> tuple[str, str, str, Any]:
    return (loc, msg, typ, value)


_BOOL_TRUE = {"1", "on", "t", "true", "y", "yes"}
_BOOL_FALSE = {"0", "off", "f", "false", "n", "no"}


def _coerce(kind: str, v: Any, loc: str, out: list) -> Any:
    """Lax-mode coercion of one value; appends an error and returns None when it fails."""
    if kind == "str":
        if isinstance(v, str):
            return v
        out.append(_err(loc, "Input should be a valid string", "string_type", v))
    elif kind == "bool":
        if isinstance(v, bool):
            return v
        if isinstance(v, int) and v in (0, 1):
            return bool(v)
        if isinstance(v, float) and v in (0.0, 1.0):
            return bool(v)
        if isinstance(v, str):
            s = v.strip().lower()
            if s in _BOOL_TRUE:
                return True
            if s in _BOOL_FALSE:
                return False
            out.append(_err(loc, "Input should be a valid boolean, unable to interpret input", "bool_parsing", v))
        elif isinstance(v, (int, float)):
            out.append(_err(loc, "Input should be a valid boolean, unable to interpret input", "bool_parsing", v))
        else:
            out.append(_err(loc, "Input should be a valid boolean", "bool_type", v))
    elif kind == "float":
        if isinstance(v, bool):
            return float(v)
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, str):
            try:
                f = float(v.strip())
                if math.isfinite(f) or v.strip().lower() in ("inf", "-inf", "nan", "infinity", "-infinity"):
                    return f
            except ValueError:
                pass
            out.append(_err(loc, "Input should be a valid number, unable to parse string as a number", "float_parsing",
                            v))
        else:
            out.append(_err(loc, "Input should be a valid number", "float_type", v))
    elif kind == "int":
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, int):
            return v
        if isinstance(v, float):
            if v.is_integer():
                return int(v)
            out.append(_err(loc, "Input should be a valid integer, got a number with a fractional part",
                            "int_from_float", v))
        elif isinstance(v, str):
            s = v.strip()
            if re.fullmatch(r"[+-]?\d+", s.replace("_", "")) and "__" not in s:
                return int(s)
            out.append(_err(loc, "Input should be a valid integer, unable to parse string as an integer",
                            "int_parsing", v))
        else:
            out.append(_err(loc, "Input should be a valid integer", "int_type", v))
    return None


def _check_field(tool: str, key: str, origins: tuple[str, ...], v: Any, out: list) -> Any:
    if v is None and "NoneType" in origins:
        return None
    kinds = [o for o in origins if o != "NoneType"]
    kind = kinds[0]
    if kind == "Literal":
        allowed = LITERALS[(tool, key)]
        if isinstance(v, str) and v in allowed:
            return v
        words = ", ".join(repr(a) for a in allowed[:-1]) + f" or {allowed[-1]!r}"
        out.append(_err(key, f"Input should be {words}", "literal_error", v))
        return None
    if kind == "list":
        if not isinstance(v, (list, tuple)):
            out.append(_err(key, "Input should be a valid list", "list_type", v))
            return None
        if tool == "file_editor":  # view_range: list[int]
            return [_coerce("int", x, f"{key}.{i}", out) for i, x in enumerate(v)]
        items = []
        for i, item in enumerate(v):  # task_list: list[TaskItem]
            loc = f"{key}.{i}"
            if not isinstance(item, dict):
                out.append(_err(loc, "Input should be a valid dictionary or instance of TaskItem", "model_type", item))
                continue
            title = item.get("title")
            if "title" not in item:
                out.append(_err(f"{loc}.title", "Field required", "missing", item))
            else:
                title = _coerce("str", title, f"{loc}.title", out)
            notes = _coerce("str", item["notes"], f"{loc}.notes", out) if "notes" in item else ""
            status = item.get("status", "todo")
            if "status" in item:
                s = status.strip().lower().replace(" ", "_").replace("-", "_") if isinstance(status, str) else status
                if s not in TASK_STATUS:
                    out.append(_err(f"{loc}.status", "Input should be 'todo', 'in_progress' or 'done'", "literal_error",
                                    s))
                status = s
            items.append({"title": title, "notes": notes, "status": status})
        return items
    return _coerce(kind, v, key, out)


def validate(tool: str, arguments: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None, list]:
    """The action model's validation of `arguments` (security_risk and summary already removed): (the validated
    action's fields, None, []) or (None, pydantic's message, [(type, loc)])."""
    errs: list = []
    action: dict[str, Any] = {}
    for key, origins, required, default in FIELDS[tool]:
        if key not in arguments:
            if required:
                errs.append(_err(key, "Field required", "missing", arguments))
            else:
                action[key] = default
            continue
        action[key] = _check_field(tool, key, origins, arguments[key], errs)
    known = {f[0] for f in FIELDS[tool]}
    for key in arguments:
        if key not in known:
            errs.append(_err(key, "Extra inputs are not permitted", "extra_forbidden", arguments[key]))
    if not errs:
        return action, None, []
    n = len(errs)
    lines = [f"{n} validation error{'s' if n > 1 else ''} for {CLASSES[tool]}"]
    for loc, msg, typ, value in errs:
        lines += [loc, f"  {msg} [type={typ}, input_value={_repr(value)}, input_type={_type_name(value)}]",
                  f"    For further information visit {PYDANTIC_URL}{typ}"]
    return None, "\n".join(lines), [(typ, tuple(int(p) if p.isdigit() else p for p in loc.split("."))) for loc, _m, typ, _v in errs]


# ---------------------------------------------------------------- one call, as Agent._get_action_event handles it

@dataclass
class Outcome:
    """What the SDK makes of one tool call."""
    requested: str                 # the model's name
    raw: str                       # the model's argument text
    status: str                    # ok | unknown | invalid
    run_name: str                  # the name the rebuild runs or checks it under (post_response modify)
    shown_name: str                # the name later requests show
    shown_args: str                # the argument text later requests show
    msg_name: str                  # the tool message's `name`
    args: Any = None               # ok: the repaired arguments (security_risk and summary included)
    action: Any = None             # ok: the validated action's fields (stuck detector)
    error: str | None = None       # invalid/unknown: the tool message's text
    vtypes: list | None = None     # invalid: pydantic's error types and locations (stuck detector)
    malformed: bool = False        # the text isn't JSON even after sanitising


def _strict_json(raw: str) -> bool:
    try:
        json.loads(raw)
        return True
    except ValueError:
        return False


def _failed_shown(raw: str, error: str) -> str:
    """_emit_tool_error: the call keeps the model's text, or a marker object when that text isn't strict JSON."""
    if _strict_json(raw):
        return raw
    return json.dumps({"_openhands_malformed_tool_call": True, "error": error})


def outcome(name: str, raw: str, grep_variant: str = "grep", validator=validate) -> Outcome:
    arguments: Any = None
    try:
        arguments = parse_tool_call_arguments(raw)
        tool, args = normalize_tool_call(name, arguments, TOOLS, grep_variant)
        if tool not in TOOLS:
            err = f"Tool '{tool}' not found. Available: {TOOLS!r}"
            return Outcome(name, raw, "unknown", name, name, _failed_shown(raw, err), tool, error=err)
        args = fix_malformed_tool_arguments(args, tool)
        shown = json.dumps(args)
        rest = dict(args)
        rest.pop("security_risk", None)
        rest.pop("summary", None)
        arguments = rest  # the keys an error lists are those validation saw
        action, message, vtypes = validator(tool, rest)
        if message is not None:
            err = f"Error validating tool '{name}': {message}. Parameters provided: {list(rest.keys())}"
            return Outcome(name, raw, "invalid", tool, name, _failed_shown(raw, err), name, error=err, vtypes=vtypes)
        return Outcome(name, raw, "ok", tool, tool, shown, tool, args=args, action=action)
    except ValueError as e:  # json.JSONDecodeError included
        s = str(e)
        display = name
        run_name = name
        if "Cannot infer" in s:
            m = re.search(r"for tool '([^']+)'", s)
            if m:
                display = run_name = m.group(1)
        elif name not in TOOLS:
            # the name the call would have run under, so the rebuild's check (and the host's text) applies
            base = _name_base(name)
            run_name = base if base in TOOLS else ALIASES.get(base, name)
        params = f"Parameters provided: {list(arguments.keys())}" if isinstance(arguments, dict) else \
            "Arguments: unparseable JSON"
        err = f"Error validating tool '{display}': {s}. {params}"
        return Outcome(name, raw, "invalid", run_name, name, _failed_shown(raw, err), display, error=err,
                       malformed=not isinstance(arguments, dict))


# ---------------------------------------------------------------- the stuck detector (conversation/stuck_detector.py)

WINDOW = 20
TH_ACTION_OBS, TH_ACTION_ERROR, TH_MONOLOGUE, TH_ALTERNATING = 4, 3, 3, 6


@dataclass
class Event:
    """An SDK event as the detector sees it. kind: system, user, agent_msg, env_msg, action, obs, error."""
    kind: str
    call_id: str = ""
    resp: int = 0              # the response an action came from (llm_response_id)
    tool: str = ""
    valid: bool = True         # action: a validated action (else action=None in the SDK)
    thought: str = ""          # action: the reply's text, on its first action only
    key: str = ""              # action: the validated action (valid) or the arguments validation saw (invalid)
    text: str = ""             # obs/error/messages
    vtypes: list | None = None
    eid: int = field(default=0)


def _validated_key(o: Outcome) -> str:
    if o.status == "ok":
        return json.dumps(o.action, sort_keys=True)
    try:
        a = json.loads(o.raw)
    except ValueError:
        return "raw:" + o.raw
    if isinstance(a, dict):
        a.pop("security_risk", None)
        a.pop("summary", None)
    return json.dumps(a, sort_keys=True)


def action_event(o: Outcome, call_id: str, resp: int, thought: str) -> Event:
    return Event("action", call_id, resp, o.shown_name if o.status != "ok" else o.run_name, o.status == "ok", thought,
                 _validated_key(o))


class StuckDetector:
    """The SDK's detector over the host's event list (`events`, root first, one per SDK event). Observation equality
    is approximated by the tool message's text (the SDK compares the observation models, metadata included)."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self.last_nudged = -1

    def add(self, e: Event) -> None:
        e.eid = len(self.events)
        self.events.append(e)

    def _since_user(self, limit: int = WINDOW) -> list[Event]:
        ev = self.events[-limit:]
        idx = next((i for i in reversed(range(len(ev))) if ev[i].kind == "user"), -1)
        return ev[idx + 1:] if idx != -1 else ev

    @staticmethod
    def _collect(events: list[Event], n: int) -> tuple[list[Event], list[Event]]:
        acts, obs = [], []
        for e in reversed(events):
            if e.kind == "action" and len(acts) < n:
                acts.append(e)
            elif e.kind in ("obs", "error") and len(obs) < n:
                obs.append(e)
            if len(acts) >= n and len(obs) >= n:
                break
        return acts, obs

    @staticmethod
    def _eq(a: Event, b: Event) -> bool:
        if a.kind != b.kind:
            return False
        if a.kind == "action":
            if not a.valid and not b.valid:
                return a.tool == b.tool and a.key == b.key
            return a.valid == b.valid and a.thought == b.thought and a.key == b.key and a.tool == b.tool
        if a.kind == "obs":
            return a.text == b.text and a.tool == b.tool
        if a.kind == "error":
            return a.text == b.text
        return a.text == b.text

    @staticmethod
    def _share_response(acts: list[Event]) -> bool:
        ids = [a.resp for a in acts if a.kind == "action" and not a.valid]
        return len(ids) != len(set(ids))

    def _pairs(self, events: list[Event] | None = None) -> tuple[list[Event], list[Event]]:
        limit = WINDOW
        while True:
            if events is None:
                events = self._since_user(limit)
            acts, obs = self._collect(events, len(events))
            widths: dict[int, int] = {}
            for a in acts:
                widths[a.resp] = widths.get(a.resp, 0) + 1
            needed = WINDOW + 2 * (max(widths.values(), default=1) - 1) * (TH_ACTION_ERROR + 1)
            if needed <= limit:
                return acts, obs
            limit = needed
            events = None

    def _streak(self, acts: list[Event], obs: list[Event]) -> int:
        if not acts or not obs or acts[0].kind != "action":
            return 0
        ref = acts[0]
        remaining = list(obs)
        ref_err: Event | None = None
        streak, counted = 0, None
        for a in acts:
            idx = next((i for i, o in enumerate(remaining) if o.call_id == a.call_id), None)
            if idx is None:
                break
            o = remaining.pop(idx)
            if o.kind != "error":
                break
            if ref_err is None:
                ref_err = o
            if not self._same_error_action(ref, a, ref_err, o):
                break
            if a.resp != counted:
                counted = a.resp
                streak += 1
        return streak

    def _same_error_action(self, ref: Event, a: Event, ref_err: Event, err: Event) -> bool:
        if ref.tool != a.tool:
            return False
        if not ref.valid and not a.valid and ref_err.vtypes and err.vtypes:
            if not any(t in ("value_error", "assertion_error") for t, _ in [*ref_err.vtypes, *err.vtypes]):
                def norm(v: list) -> list:
                    return sorted((t, tuple(0 if isinstance(p, int) else p for p in loc)) for t, loc in v)
                return norm(ref_err.vtypes) == norm(err.vtypes)
        return self._eq(ref, a)

    def nudge(self) -> str | None:
        acts, obs = self._pairs()
        if self._streak(acts, obs) != TH_ACTION_ERROR:
            return None
        a = acts[0]
        err = next(o for o in obs if o.kind == "error" and o.call_id == a.call_id)
        if err.eid == self.last_nudged:
            return None
        self.last_nudged = err.eid
        if not a.valid and err.vtypes:
            return (f"Your calls to `{a.tool}` have failed validation {TH_ACTION_ERROR} times without resolving the "
                    f"failing fields. Latest error: {err.text}. Correct the invalid or missing fields or try a "
                    "different approach before calling this tool again.")
        return (f"You've called `{a.tool}` with the same arguments {TH_ACTION_ERROR} times in a row and gotten the same "
                f"error each time: {err.text}. Repeating the exact same call again will not work — review the "
                "error message and either correct the arguments or try a different approach.")

    def is_stuck(self) -> str | None:
        events = self._since_user()
        if len(events) < min(TH_ACTION_OBS, TH_ACTION_ERROR, TH_MONOLOGUE):
            return None
        acts, obs = self._collect(events, TH_ACTION_OBS)
        if not self._share_response(acts[:TH_ACTION_OBS]) and len(acts) >= TH_ACTION_OBS and len(obs) >= TH_ACTION_OBS:
            if all(self._eq(acts[0], a) for a in acts[:TH_ACTION_OBS]) and \
                    all(self._eq(obs[0], o) for o in obs[:TH_ACTION_OBS]):
                return "Action, Observation loop detected"
        if self._streak(*self._pairs(events)) > TH_ACTION_ERROR:
            return "Action, Error loop detected"
        if len(events) >= TH_MONOLOGUE:
            count = 0
            for e in reversed(events):
                if e.kind == "agent_msg":
                    count += 1
                elif e.kind == "env_msg":
                    continue
                else:
                    break
            if count >= TH_MONOLOGUE:
                return "agent monologue"
        if len(events) >= TH_ALTERNATING:
            la, lo = [], []
            for e in reversed(events):
                if e.kind == "action" and len(la) < TH_ALTERNATING:
                    la.append(e)
                elif e.kind in ("obs", "error") and len(lo) < TH_ALTERNATING:
                    lo.append(e)
                if len(la) == TH_ALTERNATING and len(lo) == TH_ALTERNATING:
                    break
            if not self._share_response(la) and len(la) == TH_ALTERNATING and len(lo) == TH_ALTERNATING:
                if all(self._eq(la[i], la[i + 2]) for i in range(TH_ALTERNATING - 2)) and \
                        all(self._eq(lo[i], lo[i + 2]) for i in range(TH_ALTERNATING - 2)):
                    return "Alternating Action, Observation loop detected"
        return None


# ---------------------------------------------------------------- stub tools (live)

def run_tool(tool: str, args: Any) -> str:
    """Mouseion's runners never execute model-chosen commands or edits: every call is refused."""
    return f"{tool}: not executed (Mouseion's runner does not run model-chosen commands or edits)."
