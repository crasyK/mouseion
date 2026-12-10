"""The verdict lines `tools/verify.py` reads, and the report around them.

Token verdict (first match of `^(NOT IDENTICAL|NOT TOKEN-IDENTICAL|TOKEN-IDENTICAL(?: AS FAR AS RECORDED)?)`):

    TOKEN-IDENTICAL (<s> of <n> requests also byte-identical[; <extra>])
    TOKEN-IDENTICAL AS FAR AS RECORDED (…)
    NOT TOKEN-IDENTICAL: <k> problem(s)

Wire verdict (`^(NOT WIRE-IDENTICAL|WIRE-IDENTICAL(?: AS FAR AS RECORDED)?)`), in one of two forms an entry picks:
the copy's whole request sequence against the recording (`wire_sequence`), or every recorded request accounted for
(`wire_coverage`).
"""
from __future__ import annotations

import sys
from pathlib import Path


def token(problems: int, complete: bool, same_bytes: int, compared: int, *, what: str = "requests",
          extra: str = "") -> str:
    if problems:
        return f"NOT TOKEN-IDENTICAL: {problems} problem(s)"
    far = "" if complete else " AS FAR AS RECORDED"
    return f"TOKEN-IDENTICAL{far} ({same_bytes} of {compared} {what} also byte-identical{'; ' + extra if extra else ''})"


def wire_sequence(expected: list[tuple[str, str, str]], recorded: list[tuple[str, str, str]], complete: bool,
                  theirs: str) -> tuple[bool, list[str]]:
    """The copy's requests (method, path, body text) against every recorded one, in order. On a difference: the
    first one and two requests around it."""
    first = next((i for i, (a, b) in enumerate(zip(expected, recorded)) if a != b), None)
    if first is None and len(expected) == len(recorded):
        return True, [f"WIRE-IDENTICAL{'' if complete else ' AS FAR AS RECORDED'} ({len(recorded)} requests)"]
    i = first if first is not None else min(len(expected), len(recorded))
    out = [f"NOT WIRE-IDENTICAL: first difference at request {i + 1} of {len(recorded)} recorded, "
           f"{len(expected)} from the copy"]
    for j in range(max(0, i - 2), min(max(len(expected), len(recorded)), i + 3)):
        a = f"{expected[j][0]} {expected[j][1]} ({len(expected[j][2].encode())} bytes)" if j < len(expected) else "-"
        b = f"{recorded[j][0]} {recorded[j][1]} ({len(recorded[j][2].encode())} bytes)" if j < len(recorded) else "-"
        out.append(f"  {'>' if j == i else ' '} {j + 1:3}  copy {a:<48} {theirs} {b}")
    return False, out


def wire_coverage(problems: int, unsent: int, complete: bool, how: str) -> str:
    """Every recorded request is one the copy sent (`how`: by what rules), or how many it doesn't send."""
    if problems:
        return "NOT WIRE-IDENTICAL"
    if unsent:
        return f"WIRE: {unsent} recorded request(s) the copy doesn't send"
    return f"WIRE-IDENTICAL{'' if complete else ' AS FAR AS RECORDED'} ({how})"


class Report:
    """The report's lines; `finish` writes them to `--report`, prints them and gives the exit code."""

    def __init__(self, *head: str) -> None:
        self.lines: list[str] = list(head)

    def add(self, *lines: str) -> None:
        self.lines += lines

    def text(self) -> str:
        return "\n".join(self.lines) + "\n"

    def finish(self, ok: bool, path: str | None = None) -> int:
        text = self.text()
        if path:
            Path(path).write_text(text)
        sys.stdout.write(text)
        return 0 if ok else 1
