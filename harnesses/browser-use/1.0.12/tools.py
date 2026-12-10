"""browser-use 1.0.12's tools as the host stands in for them: the raw cell result turned into the tool message (the
page-to-text step of decision 32: the worker's clip and traceback filter, the parent's formatting), Pydantic AI's
argument validation and its JSON writer, and the delivery checks of finish and finish_from_repl.

Ported from browser-use 1.0.12 (MIT, Copyright (c) 2024 Gregor Zunic): repl/worker.py (`_error`, the result
message), repl/session.py (`clip`, `_head`, `RESTARTED`, the cell timeout), agent/loop.py (`python`,
`check_split_delivery`, `check_delivery`, `_unquoted`, the texts); and from pydantic-ai 2.66.0 (MIT, Copyright (c)
Pydantic Services Inc.): `pydantic_core.to_json` as `args_as_json_str` and `tool_return_ta.dump_json` use it, the
function schema's lax validation, the tool-call processing texts (_tool_execution.py). The JSON writer and the
validator are the ones Mouseion's Code Puppy entry ported from pydantic-ai 2.64.0 (harnesses/code-puppy/0.0.971/
tools.py), checked again here against pydantic-core 2.50.4 (checks/float_cases.json).

The page itself never reaches the copy: in browser-use's default mode the model writes the code that reads the page
(`cdp('Accessibility.getFullAXTree')`, `js(...)`, `page_info()`), and what that code printed is the world's raw
answer, which a recording keeps (the run wrapper's world tap, runs/2026-12-10-browser-use-rec1/world_tap.py). The
harness's own text step starts at the cell's captured output and exception and is rebuilt here.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------- texts (agent/loop.py, repl/session.py)

MAX_OUTPUT_CHARS = 12_000
CELL_TIMEOUT_S = 120
RESTARTED = "{why}. The REPL restarted: Python variables are lost; files, checkpoints and browser state survive."
NOT_RUN = "Not run: this is the delivery-only turn. Call finish or finish_from_repl now with what you have."
NO_TIME = ("Not run: the time budget is spent. The next turn is delivery-only: finish or finish_from_repl with what "
           "you have.")
NO_VISION = "(screenshot not shown: use_vision=False; read the page as text)"
DELIVERY_TOOLS = ("finish_from_repl", "finish")
REATTACH = {  # repl/session.py Repl.call, after BrowserConnectionLost
    "new": ("\n[The browser was stopped and a new one started: its tabs, logins and page state are gone, and the REPL "
            "restarted (Python variables are lost; files survive).]"),
    "same": "\n[browser-use started the daemon again on the same browser: retry; check the page state first.]",
}
FINAL = "Final result processed."
# pydantic-ai 2.66.0 _tool_execution.py
OUTPUT_SKIPPED = "Output tool not used - a final result was already processed."
TOOL_SKIPPED = "Tool not executed - a final result was already processed."
RETRY_WINS = "Output not used as the final result - addressing tool retries from this round first."
LINK = re.compile(r"\]\(<?([^)\s>]+)>?\)")
FILE = re.compile(r"`([\w./-]+\.(?:md|csv|json|jsonl|txt|tsv|xlsx|html|zip|pdf|png|jpe?g))`")


# ---------------------------------------------------------------- pydantic_core's JSON writer

def _float(v: float) -> str:
    """pydantic_core.to_json's float: Python's shortest digits, decimal for exponents -5..15 (an integral one with
    `.0`), else d[.ddd]e±x."""
    if math.isnan(v) or math.isinf(v):
        return "null"  # pydantic_core writes inf/nan as null (ser_json_inf_nan='null')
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


_ESC = {"\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r", '"': '\\"', "\\": "\\\\"}


def _string(s: str) -> str:
    return '"' + "".join(_ESC.get(ch) or (f"\\u{ord(ch):04x}" if ord(ch) < 0x20 else ch) for ch in s) + '"'


def to_json(v: Any) -> str:
    """pydantic_core.to_json of a JSON value: compact, UTF-8 as is, serde_json's string escapes."""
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


def args_as_dict(raw: str) -> dict[str, Any]:
    """BaseToolCallPart.args_as_dict for string args: `{}` for none, the INVALID_JSON wrapper for malformed or
    non-object JSON (pydantic_core.from_json: duplicate names keep the first place and the last value, as json.loads)."""
    if not raw:
        return {}
    try:
        v = json.loads(raw)
    except ValueError:
        return {"INVALID_JSON": raw}
    return v if isinstance(v, dict) else {"INVALID_JSON": raw}


def args_as_json_str(raw: str) -> str:
    """How every earlier call goes back on the wire (OpenAIChatModel._map_tool_call)."""
    return to_json(args_as_dict(raw))


# ---------------------------------------------------------------- Pydantic's lax validation of a call's arguments

TRUE = {"1", "on", "t", "true", "y", "yes"}
FALSE = {"0", "off", "f", "false", "n", "no"}


class _Err(Exception):
    def __init__(self, typ: str, msg: str, value: Any) -> None:
        self.typ, self.msg, self.value = typ, msg, value


def _one(a: dict, v: Any) -> Any:
    t = a.get("type")
    if t == "string":
        if isinstance(v, str):
            return v
        raise _Err("string_type", "Input should be a valid string", v)
    if t == "boolean":
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)) and v in (0, 1):
            return bool(v)
        if isinstance(v, str) and v.lower() in TRUE | FALSE:
            return v.lower() in TRUE
        parse = isinstance(v, (str, int, float))
        raise _Err("bool_parsing" if parse else "bool_type",
                   "Input should be a valid boolean" + (", unable to interpret input" if parse else ""), v)
    raise Unported(f"validation of a {t!r} member")


def _coerce(s: dict, v: Any, loc: list, errs: list) -> Any:
    alts = s["anyOf"] if "anyOf" in s else [s]
    if v is None and any(a.get("type") == "null" for a in alts):
        return None
    last: _Err | None = None
    for a in alts:
        if a.get("type") == "null":
            continue
        try:
            return _one(a, v)
        except _Err as e:
            last = e
    assert last is not None
    errs.append({"type": last.typ, "loc": loc, "msg": last.msg, "input": last.value})
    return v


class Unported(Exception):
    """A case this port doesn't reproduce (a replay takes it from the recording and reports it)."""


def validate(schema: dict, raw: str) -> tuple[dict | None, list[dict]]:
    """pydantic-ai's validation of a call's argument text (`validate_json(args or '{}')`, lax): (arguments, errors).
    A text that isn't JSON (json_invalid, with serde_json's message) is not ported."""
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        raise Unported("json_invalid: serde_json's parse message") from None
    if not isinstance(value, dict):
        raise Unported("arguments that are JSON but not an object")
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


def unknown_tool(name: str, names: list[str]) -> str:
    """ToolManager's message for a name no toolset has (its raw content; the wire wraps it in {"error": …})."""
    return f"Unknown tool name: {name!r}. Available tools: " + ", ".join(repr(n) for n in sorted(names))


# ---------------------------------------------------------------- one cell: the raw result to the tool message

@dataclass
class Cell:
    """One cell as the world tap logs it (world.jsonl): what the worker captured before any formatting."""
    raw_stdout: str            # the cell's output file, whole (stdout and stderr, and the worker's own notes)
    exc: list[str] | None      # traceback.format_exception(e), before the INSTALLED filter
    error_text: str | None     # the worker's one-line errors (SystemExit/KeyboardInterrupt, BrowserConnectionLost)
    images: list[dict]         # screenshot() images ({media_type, bytes})
    value: str | None          # finish_from_repl's eval result (str as is, else json.dumps(…, ensure_ascii=False))
    timed_out: bool            # the parent's cell deadline passed (the worker was killed and restarts)
    output_file: str
    timeout_s: float = CELL_TIMEOUT_S
    worker_exited: bool = False  # the worker died mid-cell (ConnectionError)
    reattach: str | None = None  # after BrowserConnectionLost: "new", "same", or the reattach error's text

    @classmethod
    def of(cls, e: dict[str, Any]) -> "Cell":
        return cls(e.get("raw_stdout") or "", e.get("exc"), e.get("error_text"), e.get("images") or [],
                   e.get("value"), bool(e.get("timed_out")), e.get("output_file") or "", e.get("timeout") or CELL_TIMEOUT_S,
                   bool(e.get("worker_exited")), e.get("reattach"))


def clip(text: str, path: str) -> str:
    """repl/session.py clip: at most MAX_OUTPUT_CHARS, then where the full text is."""
    return text if len(text) <= MAX_OUTPUT_CHARS else f"{text[:MAX_OUTPUT_CHARS]}\n[Truncated. Full captured output: {path}]"


def error_of(c: Cell, installed: list[str]) -> str | None:
    """worker._error: the traceback without installed code's frames (the image's stdlib, site-packages and browser_use
    directories, `installed`), stripped; or the worker's one-line error."""
    if c.timed_out or c.worker_exited:
        why = f"Cell timed out after {c.timeout_s:g}s" if c.timed_out else "REPL worker exited"
        return f"{RESTARTED.format(why=why)} Actions may already have happened; inspect before retrying."
    if c.error_text is not None:  # Repl.call's note after a lost browser follows the worker's one line
        return c.error_text + REATTACH.get(c.reattach or "", f"\n[{c.reattach}. Finish with what you have.]" if c.reattach else "")
    if c.exc is None:
        return None
    prefixes = tuple(installed)
    keep = [c.exc[0]] + [line for line in c.exc[1:] if not line.lstrip().startswith(prefixes)]
    return "".join(keep).strip()


def worker_output(c: Cell) -> str:
    """The result message's `output`: clip of the cell file's head (the timeout branch reads the head the hung cell
    left, session._head)."""
    return clip(c.raw_stdout[:MAX_OUTPUT_CHARS + 1], c.output_file)


def python_text(c: Cell, installed: list[str], vision: bool = False) -> tuple[str, list[Any]]:
    """loop.python's return for one cell: (the tool message's content as Pydantic AI writes a list return, the list).
    Secrets are not configured in the pilot, so Repl.call's redaction changes nothing (NOTES.md)."""
    text = worker_output(c)
    err = error_of(c, installed)
    if err:
        text = f"{text}\nError: {err}".strip()
    if c.images and not vision:
        items: list[Any] = [f"{text}\n{NO_VISION}".strip()]
    elif c.images:
        raise Unported("screenshots with use_vision=True")
    else:
        items = [text or "(no output)"]
    return to_json(items), items


def unquoted(value: str, expression: str) -> str:
    """loop._unquoted: a str result delivered as the JSON literal of a string becomes the text itself."""
    if len(value) > 1 and value[0] == value[-1] == '"' and ("\\" in value or _dumps_call(expression)):
        try:
            text = json.loads(value)
        except ValueError:
            return value
        if isinstance(text, str):
            return text
    return value


def _dumps_call(expression: str) -> bool:
    import ast
    try:
        node = ast.parse(expression.strip(), mode="eval").body
    except (SyntaxError, ValueError):
        return False
    func = node.func if isinstance(node, ast.Call) else None
    return (isinstance(func, ast.Attribute) and func.attr == "dumps") or (isinstance(func, ast.Name) and func.id == "dumps")


# ---------------------------------------------------------------- the delivery checks (agent/loop.py)

def split_delivery(calls: list[str], at: int) -> str | None:
    """check_split_delivery's refusal for the call at index `at` of a response's calls (tool names), or None."""
    others = [name for i, name in enumerate(calls) if i > at or (i < at and name in DELIVERY_TOOLS)]
    if not others:
        return None
    return (f"Not delivered: {', '.join(others)} came in the same response as this {calls[at]}, so it was not the "
            "final answer. Deliver once, in a response with no tool call after the delivery: finish_from_repl with "
            "the existing records, or finish with the full answer.")


def _holds_text(text: str) -> bool:
    return bool(re.search(r"[^\W_]", text))


def placeholder_or_missing(text: str, exists) -> str | None:
    """check_delivery's problem with a str result, or None: a placeholder ('...', ''), or links to files the
    workspace doesn't have (`exists(name)`: the world tap's answer for the workspace and its downloads/)."""
    if not _holds_text(text):
        return f"The result {text[:20]!r} is a placeholder, not the answer."
    missing = sorted({t for t in LINK.findall(text) + FILE.findall(text)
                      if not re.match(r"^([a-z][\w+.-]*:|#|//)", t, re.I) and not exists(t.split("#")[0])})
    if missing:
        return f"These linked files do not exist in the workspace: {', '.join(missing[:10])}."
    return None


def delivery_retry(problem: str) -> str:
    return (f"{problem} Deliver the actual result: finish_from_repl with the existing records, or finish with the full "
            "answer inline. Do not repeat browser actions.")


def expression_failed(error: str) -> str:
    return f"Expression failed: {error[-2000:]}"


# ---------------------------------------------------------------- live stubs (never run in Mouseion's checks)

def run_cell(code: str) -> Cell:
    raise RuntimeError("Mouseion's bare runner does not execute model-written code (tools.py)")
