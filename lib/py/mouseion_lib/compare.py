"""Comparing the copy's request with the recorded one: JSON first (members by name), then byte for byte."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

LIMIT = 20  # differences listed per request


def normalise(v: Any) -> Any:
    """Members sorted by name, recursively; arrays keep their order; a `str` subclass (a wire's marker for how a
    string is written, Crush's `Extra`) is a plain string, as JSON has it."""
    if isinstance(v, list):
        return [normalise(x) for x in v]
    if isinstance(v, dict):
        return {k: normalise(v[k]) for k in sorted(v)}
    if isinstance(v, str) and type(v) is not str:
        return str(v)
    return v


def diff(a: Any, b: Any, theirs: str, path: str = "$", out: list[str] | None = None, *, width: int = 160,
         limit: int = LIMIT) -> list[str]:
    """The places where `a` (the copy's) and `b` (the original's, named `theirs`) differ, as `path: …` lines, at most
    `limit`. Values differ when their types do (1 and 1.0, 1 and True)."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: length {len(a)} (copy) vs {len(b)} ({theirs})")
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, theirs, f"{path}[{i}]", out, width=width, limit=limit)
    elif isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a:
                out.append(f"{path}.{k}: only in {theirs}'s")
            elif k not in b:
                out.append(f"{path}.{k}: only in the copy's")
            else:
                diff(a[k], b[k], theirs, f"{path}.{k}", out, width=width, limit=limit)
    elif a != b or type(a) is not type(b):
        def show(x: Any) -> str:
            s = json.dumps(x, ensure_ascii=False)
            return s if len(s) <= width else s[:width - 3] + "..."
        out.append(f"{path}: {show(a)} (copy) vs {show(b)} ({theirs})")
    return out


def first_byte_difference(a: str, b: str, theirs: str) -> str:
    """Where two texts first differ, with 60 characters on each side."""
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return f"bytes differ at offset {i}: ...{a[max(0, i - 60):i + 60]!r} (copy) vs ...{b[max(0, i - 60):i + 60]!r} ({theirs})"


@dataclass
class Tally:
    """The comparisons of one replay: each request the copy builds against the recorded one, as report lines.

    `compare` adds one line per request: `<label>: identical, same bytes`, `<label>: identical JSON (bytes differ at
    offset …)` or `<label>: <n> differences` and the differences indented. Counts feed the verdict lines. `lines` may
    be the report's own list, when the tally's lines go between the entry's other notes."""
    theirs: str
    lines: list[str] = field(default_factory=list)
    width: int = 160
    compared: int = 0
    same_bytes: int = 0
    problems: int = 0

    def compare(self, label: str, mine: Any, mine_text: str, recorded: Any, recorded_text: str, *,
                note: str = "", extra: list[str] | None = None, strict: bool = False) -> bool:
        """One request: True when the JSON is the same (bytes may still differ). `note` ends the request's line
        (` [HTTP 500]`); `extra` are further differences the entry found (headers), listed and counted with the
        body's; `strict`: the same JSON in other bytes is a problem too (entries whose bodies must match byte for
        byte)."""
        self.compared += 1
        d = diff(normalise(mine), normalise(recorded), self.theirs, width=self.width) + list(extra or [])
        if d:
            self.problems += 1
            self.lines.append(f"{label}: {len(d)}{'+' if len(d) >= LIMIT else ''} differences{note}")
            self.lines += [f"  {x}" for x in d]
            return False
        if mine_text == recorded_text:
            self.same_bytes += 1
            self.lines.append(f"{label}: identical, same bytes{note}")
            return True
        self.lines.append(f"{label}: identical JSON ({first_byte_difference(mine_text, recorded_text, self.theirs)}){note}")
        if strict:
            self.problems += 1
            return False
        return True

    def problem(self, line: str) -> None:
        """A problem that isn't a request's difference (the run stopped, requests left over)."""
        self.problems += 1
        self.lines.append(line)
