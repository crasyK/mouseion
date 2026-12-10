"""Server-sent events split as the recording proxy splits them (`proxy/recorder.py`, `SSEStats`): events end at a
blank line (`\\n\\n`, `\\r\\n\\r\\n`), lines at `\\r\\n`, `\\n` or `\\r` only (not U+2028 inside JSON), an event's
`data:` lines joined by `\\n` with the space after the colon dropped."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

_BLANK = re.compile(r"\r?\n\r?\n")
_LINE = re.compile(r"\r\n|\n|\r")


@dataclass
class Event:
    name: str   # the `event:` field ("" when absent)
    data: str   # the joined `data:` lines


def events(text: str) -> list[Event]:
    """Every event with data, in order (a last event without its blank line included)."""
    out = []
    for block in _BLANK.split(text):
        name, data = "", []
        for line in _LINE.split(block):
            if line.startswith("data:"):
                data.append(line[5:].lstrip(" "))
            elif line.startswith("event:"):
                name = line[6:].strip()
        if data:
            out.append(Event(name, "\n".join(data)))
    return out


def objects(text: str) -> tuple[list[dict[str, Any]], bool]:
    """The events' JSON objects (data that isn't a JSON object skipped) and whether `[DONE]` came."""
    out, done = [], False
    for e in events(text):
        if e.data.strip() == "[DONE]":
            done = True
            continue
        try:
            obj = json.loads(e.data)
        except ValueError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out, done
