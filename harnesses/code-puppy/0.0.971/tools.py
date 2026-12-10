"""Code Puppy 0.0.971's tool-call pipeline as the host stands in for it, and the tools' stubs.

Ported from Code Puppy 0.0.971 (pydantic_patches.py, _pydantic_tool_helpers.py), code-puppy-core-plugins 0.0.110
(emoji_filter) and pydantic-ai 2.64.0 (tool_manager.py, messages.py BaseToolCallPart.args_as_dict/args_as_json_str,
the function schemas' lax validation); MIT Licenses (Copyright (c) 2025 Mike Pfaffenberger; Copyright (c) Pydantic
Services Inc.). Research: research/code-puppy-versions/request-assembly.md §4, tool-results.md.

What happens to a call of a declared tool, in Code Puppy's order:
1. `_repair_tool_call_json`: text that `json.loads` rejects goes through json_repair; the repair is kept only when it
   reads as an object. (json_repair itself is not ported: a replay takes the repaired arguments from the recording,
   live mode repairs only a missing closing brace or trailing comma; NOTES.md gap 2.)
2. `_sanitize_tool_call_args`: a lone `{"arguments": {...}}` envelope is unwrapped, a non-empty object to a tool that
   takes no arguments becomes `{}`; either way the text becomes `json.dumps(...)` of the result.
3. pydantic-ai validates the text (`validate_json(args or "{}")`) in lax mode: top-level members in the schema's
   order, defaults filled, `"30"` → 30, `1.0` → 1, `"true"` → True, extra members forbidden; nested objects are
   taken as they are (only checked to be objects).
4. A call that passed: emoji_filter strips emoji from `shell`'s command and file writes in the validated arguments,
   which are then written back (`call.args = json.dumps(validated)`).
5. Later requests show `pydantic_core.to_json(args_as_dict())`: compact, non-ASCII as is, pydantic_core's number
   forms; text that isn't a JSON object as `{"INVALID_JSON": <text>}`.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------- pydantic_core's JSON writer and reader


def _float(v: float) -> str:
    """pydantic_core.to_json's float: Python's repr digits, decimal for exponents -5..15, else d[.ddd]e±x."""
    if math.isnan(v) or math.isinf(v):
        return "NaN" if math.isnan(v) else ("Infinity" if v > 0 else "-Infinity")
    r = repr(v)
    if "e" not in r and "E" not in r:
        return r
    mant, exp = r.split("e")
    e = int(exp)
    if -5 <= e < 16:
        sign = "-" if mant.startswith("-") else ""
        digits = mant.lstrip("-").replace(".", "")
        if e < 0:
            return f"{sign}0.{'0' * (-e - 1)}{digits}"
        digits = digits.ljust(e + 1, "0")
        head, tail = digits[:e + 1], digits[e + 1:]
        return f"{sign}{head}.{tail or '0'}"
    return f"{mant}e{'+' if e > 0 else '-'}{abs(e)}"


_CTRL = {"\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r", '"': '\\"', "\\": "\\\\"}


def _string(s: str) -> str:
    out = []
    for ch in s:
        if ch in _CTRL:
            out.append(_CTRL[ch])
        elif ord(ch) < 0x20:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def to_json(v: Any) -> str:
    """pydantic_core.to_json of a JSON value (compact, UTF-8 as is, serde_json's string escapes)."""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return _float(v)
    if isinstance(v, str):
        return _string(v)
    if isinstance(v, list):
        return "[" + ",".join(to_json(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ",".join(_string(str(k)) + ":" + to_json(x) for k, x in v.items()) + "}"
    raise TypeError(f"not a JSON value: {type(v).__name__}")


def from_json(text: str) -> Any:
    """pydantic_core.from_json as args_as_dict uses it (duplicate names keep the last value, integers exact)."""
    return json.loads(text)


def args_as_json_str(args: str) -> str:
    """BaseToolCallPart.args_as_json_str for string args: `{}` for none, the INVALID_JSON wrapper for a non-object."""
    if not args:
        return "{}"
    try:
        v = from_json(args)
    except ValueError:
        v = None
    if not isinstance(v, dict):
        return to_json({"INVALID_JSON": args})
    return to_json(v)


# ---------------------------------------------------------------- emoji_filter (stripper.py)

EMOJI = re.compile("[\U0001f300-\U0001f5ff\U0001f600-\U0001f64f\U0001f680-\U0001f6ff\U0001f700-\U0001f77f"
                   "\U0001f780-\U0001f7ff\U0001f800-\U0001f8ff\U0001f900-\U0001f9ff\U0001fa00-\U0001fa6f"
                   "\U0001fa70-\U0001faff\U0001fb00-\U0001fbff☀-⛿✀-➿\U0001f1e6-\U0001f1ff"
                   "️‍]+")
EMOJI_NOTE = ("emoji_filter is ENABLED. Emojis were detected and stripped from `{tool}` arg(s): {fields}. This project "
              "does not allow emojis in file writes, shell commands, or assistant output — please omit them in "
              "future tool calls and responses.")


def strip_emojis(text: str) -> str:
    return EMOJI.sub("", text) if isinstance(text, str) and text else text


def emoji_filter(tool: str, args: dict[str, Any]) -> str | None:
    """emoji_filter's pre_tool_call (in place); the hook-context note when anything was stripped."""
    fields: list[str] = []

    def strip(d: dict, k: str) -> bool:
        v = d.get(k)
        if not isinstance(v, str) or not v or strip_emojis(v) == v:
            return False
        d[k] = strip_emojis(v)
        return True

    if tool == "create_file":
        if strip(args, "content"):
            fields.append("content")
    elif tool == "replace_in_file":
        reps = args.get("replacements")
        n = sum(1 for it in reps if isinstance(it, dict) and strip(it, "new_str")) if isinstance(reps, list) else 0
        if n:
            fields.append(f"replacements ({n} item{'s' if n != 1 else ''})")
    elif tool == "shell":
        if strip(args, "command"):
            fields.append("command")
    return EMOJI_NOTE.format(tool=tool, fields=", ".join(fields)) if fields else None


# ---------------------------------------------------------------- pydantic's lax validation of the tool schemas

TRUE = {"1", "on", "t", "true", "y", "yes"}
FALSE = {"0", "off", "f", "false", "n", "no"}
INT_STR = re.compile(r"\s*[+-]?(?:\d(?:_?\d)*)(?:\.0*)?\s*\Z")


class _Err(Exception):
    def __init__(self, typ: str, msg: str, value: Any) -> None:
        self.typ, self.msg, self.value = typ, msg, value


def _types(s: dict) -> list[dict]:
    return s["anyOf"] if "anyOf" in s else [s]


def _coerce(s: dict, v: Any, loc: list, errs: list) -> Any:
    alts = _types(s)
    if v is None and any(a.get("type") == "null" for a in alts):
        return None
    last: _Err | None = None
    for a in alts:
        t = a.get("type")
        if t == "null":
            continue
        try:
            return _one(a, v, loc, errs)
        except _Err as e:
            last = e
    assert last is not None
    errs.append({"type": last.typ, "loc": loc, "msg": last.msg, "input": last.value})
    return v


def _one(a: dict, v: Any, loc: list, errs: list) -> Any:
    t = a.get("type")
    if t == "string":
        if isinstance(v, str):
            return v
        raise _Err("string_type", "Input should be a valid string", v)
    if t == "integer":
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, int):
            return v
        if isinstance(v, float):
            if v.is_integer():
                return int(v)
            raise _Err("int_from_float", "Input should be a valid integer, got a number with a fractional part", v)
        if isinstance(v, str):
            if INT_STR.match(v):
                return int(v.strip().split(".")[0].replace("_", ""))
            raise _Err("int_parsing", "Input should be a valid integer, unable to parse string as an integer", v)
        raise _Err("int_type", "Input should be a valid integer", v)
    if t == "boolean":
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)) and v in (0, 1):
            return bool(v)
        if isinstance(v, str) and v.lower() in TRUE | FALSE:
            return v.lower() in TRUE
        raise _Err("bool_parsing" if isinstance(v, (str, int, float)) else "bool_type",
                   "Input should be a valid boolean" + (", unable to interpret input"
                                                         if isinstance(v, (str, int, float)) else ""), v)
    if t == "array":
        if not isinstance(v, list):
            raise _Err("list_type", "Input should be a valid array", v)
        items = a.get("items") or {}
        return [_coerce(items, x, [*loc, i], errs) if items else x for i, x in enumerate(v)]
    if t == "object":
        # nested objects are validated as dicts only (replace_in_file's replacements: the schema sent to the model
        # lists members, the validator takes any object as it is)
        if not isinstance(v, dict):
            raise _Err("dict_type", "Input should be an object", v)
        return v
    return v



def validate(schema: dict, value: Any) -> tuple[dict | None, list[dict]]:
    """The function schema's validation of parsed arguments: (validated arguments, errors)."""
    if not isinstance(value, dict):
        return None, [{"type": "dict_type", "loc": [], "msg": "Input should be an object", "input": value}]
    props = schema.get("properties") or {}
    errs: list[dict] = []
    out: dict[str, Any] = {}
    for k, p in props.items():
        if k in value:
            out[k] = _coerce(p, value[k], [k], errs)
        elif k in schema.get("required", []):
            errs.append({"type": "missing", "loc": [k], "msg": "Field required", "input": value})
        elif "default" in p:
            out[k] = p["default"]
    for k, x in value.items():
        if k not in props:
            errs.append({"type": "extra_forbidden", "loc": [k], "msg": "Extra inputs are not permitted", "input": x})
    return (None, errs) if errs else (out, [])


# ---------------------------------------------------------------- one call

@dataclass
class Outcome:
    status: str                      # "ok" | "invalid" | "unknown"
    args: Any = None                 # the arguments the call runs with (ok) or was checked with
    args_text: str = ""              # what later requests show (pydantic_core.to_json of args_as_dict())
    call_args: str = ""              # `call.args` as Python holds it afterwards (the summary transcript's text)
    errors: list[dict] = field(default_factory=list)  # pydantic's errors (live mode; a replay has the recorded text)
    note: str | None = None          # emoji_filter's hook context
    repaired: bool = False           # json_repair changed the text


def _minimal_repair(text: str) -> str | None:
    """A stand-in for json_repair (live mode only): a trailing comma or missing closing brackets."""
    t = re.sub(r",\s*([}\]])", r"\1", text.strip())
    for tail in ("", "}", '"}', "]}", '"]}', "}}"):
        try:
            v = json.loads(t + tail)
        except ValueError:
            continue
        return json.dumps(v) if isinstance(v, dict) else None
    return None


def outcome(tool: str, raw: str, schemas: dict[str, dict], repaired_from_record: str | None = None) -> Outcome:
    """What Code Puppy makes of a call of `tool` with argument text `raw`. `repaired_from_record`: the arguments
    json_repair produced, as a replay finds them in the recording (None: not recorded; live mode repairs itself)."""
    if tool not in schemas:
        return Outcome("unknown", args_text=args_as_json_str(raw), call_args=raw)
    schema = schemas[tool]
    text = raw
    repaired = False
    if text:
        try:
            json.loads(text)
        except ValueError:
            fixed = repaired_from_record if repaired_from_record is not None else _minimal_repair(text)
            if fixed is not None and fixed != text:
                text, repaired = fixed, True
    # _sanitize_tool_call_args
    if text:
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            props = schema.get("properties") if isinstance(schema.get("properties"), dict) else None
            san = parsed
            if list(parsed) == ["arguments"] and props is not None and "arguments" not in props:
                inner = parsed["arguments"]
                if isinstance(inner, str):
                    try:
                        inner = json.loads(inner)
                    except ValueError:
                        inner = None
                if isinstance(inner, dict):
                    san = inner
            if san and not props and schema.get("additionalProperties") is False \
                    and "object" in (schema.get("type", "object") if isinstance(schema.get("type"), list)
                                     else [schema.get("type", "object")]):
                san = {}
            if san is not parsed:
                text = json.dumps(san)
    try:
        value = json.loads(text or "{}")
    except ValueError as e:
        return Outcome("invalid", args={"INVALID_JSON": text}, args_text=args_as_json_str(text), call_args=text,
                       errors=[{"type": "json_invalid", "loc": [], "msg": f"Invalid JSON: {e.msg}", "input": text}],
                       repaired=repaired)
    validated, errs = validate(schema, value)
    if validated is None:
        shown = args_as_json_str(text)
        return Outcome("invalid", args=json.loads(shown), args_text=shown, call_args=text, errors=errs,
                       repaired=repaired)
    note = emoji_filter(tool, validated)
    written = json.dumps(validated)
    return Outcome("ok", args=validated, args_text=args_as_json_str(written), call_args=written, note=note,
                   repaired=repaired)


def errors_text(errors: list[dict]) -> str:
    """The tool message of a call that failed validation, as pydantic-ai writes it."""
    return to_json({"error": errors})


def unknown_text(name: str, names: list[str]) -> str:
    return to_json({"error": f"Unknown tool name: {name!r}. Available tools: "
                             + ", ".join(repr(n) for n in sorted(names))})


# ---------------------------------------------------------------- the summary transcript's view of results

# Return types (probed from Code Puppy's own functions): pydantic models print as `k=repr(v) …`, dicts as dicts.
MODEL_TOOLS = {"grep", "list_agents", "list_files", "read_file", "shell", "invoke_agent"}
NESTED = {("grep", "matches"): "MatchInfo", ("list_agents", "agents"): "AgentInfo"}


def _model_str(d: dict) -> str:
    return " ".join(f"{k}={v!r}" for k, v in d.items())


class _Model:
    def __init__(self, cls: str, d: dict) -> None:
        self.cls, self.d = cls, d

    def __repr__(self) -> str:
        return f"{self.cls}({', '.join(f'{k}={v!r}' for k, v in self.d.items())})"


def result_str(tool: str, content: str) -> str:
    """str() of the object a tool returned, from the JSON text its tool message carries (tool_return_text)."""
    try:
        v = json.loads(content)
    except ValueError:
        return content
    if not isinstance(v, dict):
        return content
    if tool in MODEL_TOOLS:
        d = dict(v)
        for (t, k), cls in NESTED.items():
            if t == tool and isinstance(d.get(k), list):
                d[k] = [_Model(cls, x) if isinstance(x, dict) else x for x in d[k]]
        return _model_str(d)
    return str(v)


# ---------------------------------------------------------------- live stubs (never run in Mouseion's checks)

def run_tool(tool: str, args: Any) -> str:
    """Mouseion's runners never execute model-chosen commands: every tool refuses."""
    return to_json({"error": f"{tool} is not available in this rebuild's live mode"})
