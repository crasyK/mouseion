"""A recording: the lines Mouseion's proxy (`proxy/recorder.py`) writes for one trial, one JSON object per request.

A line has `seq`, `method`, `url_path` (older lines: `path`, relative to `/v1` unless the proxy answered it itself),
`status`, `req_text`, `req_headers`, `resp_text`, `ts`, `latency_s`, and `error` / `client_disconnected` when the
client never got a whole answer.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Iterable

Line = dict[str, Any]


def read_lines(path: str | Path) -> list[Line]:
    """Every line of a recording, in order."""
    return [json.loads(x) for x in Path(path).read_text("utf-8").split("\n") if x.strip()]


def url_path(e: Line) -> str:
    """The request's path at the endpoint (`/v1/chat/completions`), for old and new proxy lines alike."""
    if e.get("url_path"):
        return e["url_path"]
    p = e.get("path", "")
    return p if e.get("answered_by") == "proxy" else "/v1" + p


def answered(e: Line) -> bool:
    """Whether the client got a whole answer with status 200 (no error, no hang-up)."""
    return not e.get("error") and not e.get("client_disconnected") and int(e.get("status") or 0) == 200


def summary(e: Line) -> str:
    """The line as a report names a request it doesn't compare: `seq <n> <method> <path> (HTTP <status>)`."""
    def field(k: str) -> str:
        return "" if e.get(k) is None else json.dumps(e[k], ensure_ascii=False)
    return f"seq {field('seq')} {e.get('method', '')} {url_path(e)} (HTTP {field('status')})"


def incomplete(e: Line) -> bool:
    """The answer broke off (a timeout, a dropped connection): the client never got it."""
    return bool(e.get("client_disconnected") or e.get("error"))


def requests(lines: Iterable[Line], *, method: str = "POST", path: str | None = None,
             suffix: str | None = None, where: Callable[[Line], bool] | None = None) -> list[Line]:
    """The lines of one kind of request (by method and exact path or path suffix) that carry a body, each with its
    body parsed as `body`."""
    out = []
    for e in lines:
        p = url_path(e)
        if e.get("method") != method or not e.get("req_text"):
            continue
        if path is not None and p != path or suffix is not None and not p.endswith(suffix):
            continue
        if where is not None and not where(e):
            continue
        e["body"] = json.loads(e["req_text"])
        out.append(e)
    return out


def sequence(lines: Iterable[Line]) -> list[tuple[str, str, str]]:
    """Every recorded request as (method, path, body text): what a wire comparison checks."""
    return [(e["method"], url_path(e), e.get("req_text") or "") for e in lines]
