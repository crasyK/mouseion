"""The copy's live mode: one HTTP post with the harness's retry policy as data, and the run's end.

Written in every entry and run in almost none (Mouseion never runs a harness against a real endpoint in its checks):
what differs between the entries is the endpoint, the headers and the policy (`Retry`: which statuses are sent again,
how often, how long to wait), so those are parameters; the body's bytes stay the entry's wire.
"""
from __future__ import annotations

import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Collection

from fausth.engine import InfraFailure

from .cli import write_log
from .harness import run_end

NO_ANSWER = 0                                         # the status of a request that got no answer at all
SERVER_ERRORS = frozenset(range(500, 600))
OPENAI_SDK = frozenset({NO_ANSWER, 408, 409, 429}) | SERVER_ERRORS   # what the OpenAI SDKs send again


@dataclass(frozen=True)
class Retry:
    """A retry policy: `tries` in all, a failed one sent again when its status (`NO_ANSWER` for a connection error or
    a timeout) is in `statuses`, after `wait(n)` seconds (n = 0 after the first failure)."""
    tries: int = 1
    statuses: Collection[int] = frozenset({NO_ANSWER}) | SERVER_ERRORS
    wait: Callable[[int], float] = lambda n: 0.0

    def again(self, status: int, n: int) -> bool:
        """Whether the n-th failure (from 0) with this status is sent again."""
        return n + 1 < self.tries and status in self.statuses


def post(url: str, data: bytes | str, headers: dict[str, str], *, retry: Retry = Retry(), timeout: float = 600,
         fail: Callable[[str], Exception] = InfraFailure, sleep: Callable[[float], None] = time.sleep,
         opener: Callable[..., Any] = urllib.request.urlopen) -> str:
    """POST `data` and give the answer's text; a failure the policy doesn't send again raises `fail(why)`."""
    body = data.encode("utf-8") if isinstance(data, str) else data
    n = 0
    while True:
        try:
            with opener(urllib.request.Request(url, body, headers), timeout=timeout) as res:
                return res.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            status, why = e.code, f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            status, why = NO_ANSWER, f"the endpoint is unreachable ({e})"
        if not retry.again(status, n):
            raise fail(why)
        sleep(retry.wait(n))
        n += 1


def finish(log: Any, path: str | None) -> int:
    """The live run's end: its log to `--log`, the end reason printed."""
    write_log(path, log)
    sys.stdout.write(f"run ended: {run_end(log)}\n")
    return 0
