"""Vanna 2.0.2's four tools as the quickstart registers them, rebuilt from the world's raw answers.

Ported from Vanna 2.0.2 (MIT License, Copyright (c) 2024 Vanna.AI); the pandas 3.0.0 and pydantic 2.12.5 behaviour
the tools' texts depend on is ported too (both BSD-3-Clause / MIT; the rules below, checked against the libraries
themselves in checks/port_check.py). research/vanna-versions/tool-results.md has every text.

What Vanna's code does and the copy redoes here: the registry's argument check (pydantic's model_validate and its
error text), RunSqlTool and SqliteRunner from sqlite3's answer on (dict rows, DataFrame, CSV, the 1,000-character
cut, the file name), the local file system (per-user folder, path check, the files RunSqlTool wrote),
VisualizeDataTool from the file on (pandas' reading for the counts), DemoAgentMemory (difflib and Jaccard), and the
agent's rule for a failed result (`result.error or "Tool execution failed"`). What it takes from the world log
(run file's mouseion_vanna.py): sqlite3's answers, the uuid4 values RunSqlTool draws, and whether Plotly's chart came
out.
"""
from __future__ import annotations

import base64
import csv
import difflib
import hashlib
import io
import posixpath
import re
from dataclasses import dataclass, field
from typing import Any

PYDANTIC_URL = "https://errors.pydantic.dev/2.12/v/"
USER_ID = "admin1"   # the notebook's SimpleUserResolver for admin@example.com
USER_DIR = hashlib.sha256(USER_ID.encode()).hexdigest()[:16]   # LocalFileSystem's per-user folder


class World(Exception):
    """The world log disagrees with what the copy does (a different SQL, a missing entry)."""


# ---------------------------------------------------------------- pydantic 2.12.5's lax checks and texts

# The four argument models: field, kind, required, default (in model order: pydantic reports errors in it).
MODELS: dict[str, tuple[str, list[tuple[str, str, bool, Any]]]] = {
    "run_sql": ("RunSqlToolArgs", [("sql", "str", True, None)]),
    "visualize_data": ("VisualizeDataArgs", [("filename", "str", True, None), ("title", "str?", False, None)]),
    "save_question_tool_args": ("SaveQuestionToolArgsParams", [
        ("question", "str", True, None), ("tool_name", "str", True, None), ("args", "dict", True, None)]),
    "search_saved_correct_tool_uses": ("SearchSavedCorrectToolUsesParams", [
        ("question", "str", True, None), ("limit", "int?", False, 10),
        ("similarity_threshold", "float?", False, 0.7), ("tool_name_filter", "str?", False, None)]),
}

_INT = re.compile(r"[+-]?\d+")
_FLOAT = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?|[+-]?(inf|infinity|nan)", re.I)


def input_value(v: Any) -> str:
    """pydantic-core's input_value: the repr, cut when longer than 50 UTF-8 bytes to its first 25 bytes (back to a
    character boundary), `...`, its last 24 (forward to one)."""
    r = repr(v)
    b = r.encode()
    if len(b) <= 50:
        return r
    start = 25
    while start > 0 and (b[start] & 0xC0) == 0x80:
        start -= 1
    end = len(b) - 24
    while end < len(b) and (b[end] & 0xC0) == 0x80:
        end += 1
    return b[:start].decode() + "..." + b[end:].decode()


class Invalid(Exception):
    pass


def _check(kind: str, v: Any) -> Any:
    """One field in lax mode: the value pydantic keeps, or Invalid(type, message)."""
    nullable = kind.endswith("?")
    k = kind.rstrip("?")
    if v is None and nullable:
        return None
    if k == "str":
        if isinstance(v, str):
            return v
        raise Invalid("string_type", "Input should be a valid string")
    if k == "dict":
        if isinstance(v, dict):
            return dict(v)
        raise Invalid("dict_type", "Input should be a valid dictionary")
    if k == "int":
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, int):
            return v
        if isinstance(v, float):
            if v.is_integer() and -2**63 <= v < 2**63:
                return int(v)
            if v.is_integer():
                raise Invalid("int_parsing_size", "Unable to parse input string as an integer, exceeded maximum size")
            raise Invalid("int_from_float", "Input should be a valid integer, got a number with a fractional part")
        if isinstance(v, str):
            s = v.strip()
            if _INT.fullmatch(s):
                return int(s)
            raise Invalid("int_parsing", "Input should be a valid integer, unable to parse string as an integer")
        raise Invalid("int_type", "Input should be a valid integer")
    if k == "float":
        if isinstance(v, bool):
            return float(v)
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, str):
            s = v.strip()
            if _FLOAT.fullmatch(s):
                return float(s)
            raise Invalid("float_parsing", "Input should be a valid number, unable to parse string as a number")
        raise Invalid("float_type", "Input should be a valid number")
    raise AssertionError(kind)


def validate(tool: str, args: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """model_validate(args) for the tool's model: (values, "") or (None, str(ValidationError))."""
    title, fields = MODELS[tool]
    out: dict[str, Any] = {}
    errors: list[str] = []
    for name, kind, required, default in fields:
        if name not in args:
            if required:
                errors.append(f"{name}\n  Field required [type=missing, input_value={input_value(args)}, "
                              f"input_type={type(args).__name__}]\n    For further information visit "
                              f"{PYDANTIC_URL}missing")
            else:
                out[name] = default
            continue
        v = args[name]
        try:
            out[name] = _check(kind, v)
        except Invalid as e:
            typ, msg = e.args
            errors.append(f"{name}\n  {msg} [type={typ}, input_value={input_value(v)}, input_type={type(v).__name__}]"
                          f"\n    For further information visit {PYDANTIC_URL}{typ}")
    if errors:
        n = len(errors)
        return None, f"{n} validation error{'s' if n > 1 else ''} for {title}\n" + "\n".join(errors)
    return out, ""


# ---------------------------------------------------------------- pandas 3.0.0: rows → DataFrame → to_csv

def _value(v: Any) -> Any:
    if isinstance(v, dict) and set(v) == {"$bytes"}:
        return base64.b64decode(v["$bytes"])
    return v


def dict_rows(columns: list[str], rows: list[list[Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    """`[dict(row) for row in rows]` with sqlite3.Row: one key per name as Row.keys() gives them (a name twice is one
    key), each the value of the first column whose name equals it ignoring ASCII case (Row's lookup)."""
    def first(name: str) -> int:
        low = name.encode().lower()
        return next(i for i, c in enumerate(columns) if c.encode().lower() == low)
    keys = list(dict.fromkeys(columns))
    idx = [first(k) for k in keys]
    return keys, [{k: _value(r[i]) for k, i in zip(keys, idx)} for r in rows]


def _column_texts(vals: list[Any]) -> list[str]:
    """How DataFrame(records).to_csv writes one column's values (dtype inferred as pandas 3.0.0 does for what
    sqlite3 returns: int, float, str, bytes, None)."""
    present = [v for v in vals if v is not None]
    has_none = len(present) < len(vals)
    if not present:
        return ["" for _ in vals]
    ints = all(isinstance(v, int) and not isinstance(v, bool) for v in present)
    nums = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in present)
    if ints and not has_none:
        return [str(v) for v in vals]
    if nums and (not ints or all(-2**63 <= v < 2**63 for v in present)):
        return ["" if v is None else repr(float(v)) for v in vals]   # float64: NaN for None
    return ["" if v is None else str(v) for v in vals]                # str or object


def to_csv(keys: list[str], records: list[dict[str, Any]]) -> str:
    cols = [_column_texts([r[k] for r in records]) for k in keys]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL, quotechar='"', doublequote=True)
    w.writerow([str(k) for k in keys])
    for i in range(len(records)):
        w.writerow([c[i] for c in cols])
    return buf.getvalue()


def csv_shape(text: str) -> tuple[int, int]:
    """pd.read_csv(io.StringIO(text)).shape for a CSV to_csv wrote: the header's width, and the records after it
    but blank lines, which read_csv skips: an empty line or one of only spaces and tabs, unquoted (to_csv never quotes
    such a value, and quotes an empty one)."""
    records = list(csv.reader(io.StringIO(text)))
    rows = [r for r in records[1:] if not (len(r) == 0 or (len(r) == 1 and r[0] and set(r[0]) <= {" ", "\t"}))]
    return len(rows), len(records[0])


# ---------------------------------------------------------------- the tools

@dataclass
class Result:
    success: bool
    text: str          # result_for_llm when success, else result.error

    def content(self) -> str:
        """What the agent puts in the tool message: result_for_llm, or `result.error or "Tool execution failed"`."""
        return self.text if self.success else (self.text or "Tool execution failed")


@dataclass
class Memory:
    """DemoAgentMemory(max_items=1000): tool memories only (no text-memory tool is registered)."""
    items: list[dict[str, Any]] = field(default_factory=list)

    @staticmethod
    def _normalize(text: str) -> str:
        return " ".join(text.lower().split())

    @classmethod
    def similarity(cls, a: str, b: str) -> float:
        a_norm, b_norm = cls._normalize(a), cls._normalize(b)
        ta, tb = set(a_norm.lower().split()), set(b_norm.lower().split())
        if not ta and not tb:
            jaccard = 1.0
        elif not ta or not tb:
            jaccard = 0.0
        else:
            jaccard = len(ta & tb) / max(1, len(ta | tb))
        ratio = difflib.SequenceMatcher(None, a_norm, b_norm).ratio()
        return max(jaccard, ratio)

    def save(self, question: str, tool_name: str, args: dict[str, Any]) -> None:
        self.items.append({"question": question, "tool_name": tool_name, "args": args})
        if len(self.items) > 1000:
            del self.items[:len(self.items) - 1000]

    def search(self, question: str, limit: int, threshold: float, tool_filter: str | None) -> list[tuple[dict, float]]:
        q = self._normalize(question)
        scored = [(m, min(self.similarity(q, m["question"]), 1.0)) for m in self.items
                  if tool_filter is None or m["tool_name"] == tool_filter]
        scored = [(m, s) for m, s in scored if s >= threshold]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:limit]


@dataclass
class Tools:
    """The tools' state across one process: the files RunSqlTool wrote (by path under the user's folder) and the
    memory. A two-question task keeps both from the first question to the second, as the original's process does."""
    files: dict[str, str] = field(default_factory=dict)
    memory: Memory = field(default_factory=Memory)

    # -- LocalFileSystem
    @staticmethod
    def _resolve(path: str) -> str:
        """LocalFileSystem._resolve_path: the user's folder joined with `path` (an absolute path replaces it), which
        must stay inside the folder; the folder as "" and a file as its path relative to it."""
        root = "/w/" + USER_DIR
        p = posixpath.normpath(posixpath.join(root, path))
        if p == root:
            return ""
        if not p.startswith(root + "/"):
            raise PermissionError(f"Access denied: path '{path}' is outside user directory")
        return p[len(root) + 1:]

    def write(self, name: str, content: str) -> None:
        self.files[self._resolve(name)] = content

    def read(self, name: str) -> str:
        """LocalFileSystem.read_file: the user's folder holds only the files RunSqlTool wrote (a fresh container)."""
        rel = self._resolve(name)
        if rel == "":
            raise IsADirectoryError(f"'{name}' is a directory, not a file")
        if rel not in self.files:
            raise FileNotFoundError(f"File '{name}' does not exist")
        return self.files[rel]

    # -- the registry's execute (tool found; admin has every group)
    def run(self, tool: str, args: dict[str, Any], world: "WorldLog") -> Result:
        values, err = validate(tool, args)
        if values is None:
            return Result(False, f"Invalid arguments: {err}")
        if tool == "run_sql":
            return self.run_sql(values["sql"], world)
        if tool == "visualize_data":
            return self.visualize(values["filename"], world)
        if tool == "save_question_tool_args":
            self.memory.save(values["question"], values["tool_name"], values["args"])
            return Result(True, f"Successfully saved usage pattern for '{values['tool_name']}' tool")
        if tool == "search_saved_correct_tool_uses":
            return self.search(values)
        raise AssertionError(tool)

    def run_sql(self, sql: str, world: "WorldLog") -> Result:
        e = world.take("sql")
        if e.get("sql") != sql:
            raise World(f"the world log's SQL differs: {e.get('sql')!r} vs the copy's {sql!r}")
        if "error" in e:
            return Result(False, e["error"]["text"])
        words = sql.strip().upper().split()
        if not words:
            return Result(False, "list index out of range")     # SqliteRunner's query_type, after execute
        if words[0] == "SELECT":
            if "fetch_error" in e:
                return Result(False, e["fetch_error"]["text"])
            rows = e["rows"]
            if not rows:
                return Result(True, "Query executed successfully. No rows returned.")
            keys, records = dict_rows(e["columns"], rows)
            csv_content = to_csv(keys, records)
            file_id = world.take("uuid4")["value"][:8]
            filename = f"query_results_{file_id}.csv"
            self.write(filename, csv_content)
            preview = csv_content
            if len(preview) > 1000:
                preview = (preview[:1000] + "\n(Results truncated to 1000 characters. FOR LARGE RESULTS YOU DO NOT "
                           "NEED TO SUMMARIZE THESE RESULTS OR PROVIDE OBSERVATIONS. THE NEXT STEP SHOULD BE A "
                           "VISUALIZE_DATA CALL)")
            return Result(True, f"{preview}\n\nResults saved to file: {filename}\n\n**IMPORTANT: FOR VISUALIZE_DATA "
                                f"USE FILENAME: {filename}**")
        if "commit_error" in e:
            return Result(False, e["commit_error"]["text"])
        if "rowcount" not in e:
            raise World("the world log has no rowcount for a statement that isn't a SELECT")
        # DataFrame({"rows_affected": [rowcount]}): never empty, so len(df) is 1 whatever the count
        return Result(True, "Query executed successfully. 1 row(s) affected.")

    def visualize(self, filename: str, world: "WorldLog") -> Result:
        try:
            content = self.read(filename)
        except (FileNotFoundError, PermissionError, IsADirectoryError) as e:
            return Result(False, str(e))
        rows, cols = csv_shape(content)
        c = world.take("chart")
        if "error" in c:
            return Result(False, c["error"]["text"])
        return Result(True, f"Created visualization from '{filename}' ({rows} rows, {cols} columns).")

    def search(self, v: dict[str, Any]) -> Result:
        found = self.memory.search(v["question"], v["limit"] or 10, v["similarity_threshold"] or 0.7,
                                   v["tool_name_filter"])
        if not found:
            return Result(True, "No similar tool usage patterns found for this question.")
        text = f"Found {len(found)} similar tool usage pattern(s):\n\n"
        for i, (m, s) in enumerate(found, 1):
            text += f"{i}. {m['tool_name']} (similarity: {s:.2f})\n"
            text += f"   Question: {m['question']}\n"
            text += f"   Args: {m['args']}\n\n"
        return Result(True, text.strip())


class WorldLog:
    """The world log's entries by kind, taken in order."""

    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.entries = entries
        self.queues: dict[str, list[dict[str, Any]]] = {}
        for e in entries:
            self.queues.setdefault(e.get("kind", ""), []).append(e)
        self.used: dict[str, int] = {}

    def take(self, kind: str) -> dict[str, Any]:
        q = self.queues.get(kind, [])
        i = self.used.get(kind, 0)
        if i >= len(q):
            raise World(f"the world log has no {kind} entry {i + 1}")
        self.used[kind] = i + 1
        return q[i]

    def left(self) -> dict[str, int]:
        return {k: len(q) - self.used.get(k, 0) for k, q in self.queues.items()
                if k in ("sql", "uuid4", "chart") and len(q) > self.used.get(k, 0)}


def vanna_arguments(raw: Any) -> dict[str, Any]:
    """OpenAILlmService.stream_request's reading of a call's argument text (`b.get("arguments") or "{}"`, then
    json.loads; a value that isn't an object is wrapped as {"args": …}, a text that isn't JSON as {"_raw": …})."""
    import json
    text = raw or "{}"
    try:
        loaded = json.loads(text)
    except Exception:  # noqa: BLE001
        return {"_raw": text}
    return loaded if isinstance(loaded, dict) else {"args": loaded}
