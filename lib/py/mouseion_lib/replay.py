"""The replay loop's shared part: the copy's requests walk one recorded request stream.

Each request the copy builds is compared with the next recorded one (`compare.Tally`), its (method, path, body) kept
for the wire verdict. A recorded request whose answer never came whole is, when the entry's harness re-sends such a
request unchanged (`resend=True`, most do: the SDK's and the harness's retries), sent again: the next recorded
request is compared with the same body, and the abandoned one becomes an `attempt` text for the engine (Fausth 0.7.3
§7: the response's `attempts`, logged, never rendered). Retry budgets and back-off stay the harness's (host-side).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from fausth.engine import HostEnd, InfraFailure
from fausth.values import canonical, parse_json

from . import recording, verdict
from .cli import write_log
from .compare import Tally

Line = dict[str, Any]


def default_attempt(e: Line) -> str:
    return f"seq {e.get('seq')}: no answer (status {e.get('status')}, {e.get('error') or 'disconnected'})"


@dataclass
class Stream:
    lines: list[Line]                       # the recorded requests of this stream, in order, bodies parsed
    tally: Tally
    method: str = "POST"
    path: str = "/v1/chat/completions"      # the path the copy's requests go to (for the wire verdict)
    resend: bool = True                     # an unanswered request is sent again unchanged
    resend_note: str = "sends the same request again"
    attempt_text: Callable[[Line], str] = default_attempt
    label: Callable[[int, Line], str] = lambda n, e: f"request {n} (seq {e['seq']})"
    answered: Callable[[Line], bool] = recording.answered   # what counts as a whole answer for this harness
    k: int = 0                              # recorded requests used
    resent: int = 0
    ended: str = ""
    expected: list[tuple[str, str, str]] = field(default_factory=list)

    def send(self, mine: Any, text: str) -> tuple[Line, list[str]]:
        """The recorded request that answered the copy's `mine` (written as `text`) and the attempts before it.
        Raises HostEnd where the recording ends."""
        attempts: list[str] = []
        while True:
            if self.k >= len(self.lines):
                self.ended = f"the recording ends before the copy's request {self.k + 1}"
                raise HostEnd(self.ended)
            e = self.lines[self.k]
            self.k += 1
            self.expected.append((self.method, self.path, text))
            self.tally.compare(self.label(self.k, e), mine, text, e["body"], e["req_text"])
            if self.answered(e) or not self.resend:
                return e, attempts
            self.resent += 1
            attempts.append(self.attempt_text(e))
            self.tally.lines.append(f"  no answer (status {e.get('status')}, {e.get('error') or 'disconnected'}): "
                                    f"{self.resend_note}")

    def left(self) -> int:
        """Recorded requests the copy never sent."""
        return len(self.lines) - self.k

    def next_body(self) -> dict[str, Any] | None:
        """The next recorded request's body (where a tool result the copy needs is), or None."""
        return self.lines[self.k]["body"] if self.k < len(self.lines) else None


# ---------------------------------------------------------------- the calls of a reply

ANY: Any = object()   # `Calls.take`/`advance` without arguments to match


def same_arguments(text: str, args: Any, *, loads: Callable[[str], Any] = parse_json, empty: Any = ANY) -> bool:
    """Whether a call's argument text (as the model sent it) reads as the arguments the engine ran it with, by
    canonical form (Fausth §1). `empty`: what an empty or blank text stands for (`{}` for harnesses that read it so);
    a text that isn't JSON matches only that too."""
    if not text.strip():
        return empty is not ANY and canonical(empty) == canonical(args)
    try:
        return canonical(loads(text)) == canonical(args)
    except ValueError:
        return empty is not ANY and canonical(empty) == canonical(args)


class Calls:
    """The calls of the reply the engine is working through, so that a binding (a tool's, `pre_check`'s) finds the
    recorded call it stands for: by tool name and, when given, by arguments. `take` removes the first match (calls
    may run in any order); `advance` walks forward from the last one found (the engine's order, nothing removed)."""

    def __init__(self, *, name: Callable[[Any], str] = lambda c: c["function"]["name"],
                 arguments: Callable[[Any], str] = lambda c: c["function"]["arguments"],
                 same: Callable[[str, Any], bool] = same_arguments) -> None:
        self.name, self.arguments, self.same = name, arguments, same
        self.items: list[Any] = []
        self.cursor = -1

    def reply(self, calls: Iterable[Any]) -> None:
        """A new reply's calls, in order."""
        self.items, self.cursor = list(calls), -1

    def _fits(self, c: Any, tool: str, args: Any) -> bool:
        return self.name(c) == tool and (args is ANY or self.same(self.arguments(c), args))

    def _missing(self, tool: str, args: Any) -> InfraFailure:
        return InfraFailure(f"no pending call of {tool}{'' if args is ANY else ' with these arguments'}")

    def take(self, tool: str, args: Any = ANY, *, where: Callable[[Any], bool] | None = None) -> Any:
        """Remove and give the first call of `tool` (with these arguments; and `where`)."""
        for i, c in enumerate(self.items):
            if self._fits(c, tool, args) and (where is None or where(c)):
                return self.items.pop(i)
        raise self._missing(tool, args)

    def advance(self, tool: str, args: Any = ANY) -> Any:
        """The next call of `tool` (with these arguments) after the last one found; it becomes the current one."""
        for i in range(self.cursor + 1, len(self.items)):
            if self._fits(self.items[i], tool, args):
                self.cursor = i
                return self.items[i]
        raise self._missing(tool, args)

    def __len__(self) -> int:
        return len(self.items)


# ---------------------------------------------------------------- the replay's end

def finish(report: verdict.Report, tally: Tally, complete: bool, expected: list[tuple[str, str, str]],
           lines: list[Line], theirs: str, opt: Any, log: Any = None, *, what: str = "requests",
           more_log: str = "") -> int:
    """The verdicts of a replay whose wire is one request sequence: the token line, the wire lines against every
    recorded request, the log to `--log`, the report to `--report`; the exit code."""
    report.add(verdict.token(tally.problems, complete, tally.same_bytes, tally.compared, what=what))
    wire_ok, out = verdict.wire_sequence(expected, recording.sequence(lines), complete, theirs)
    report.add(*out)
    write_log(getattr(opt, "log", None), log, more_log)
    return report.finish(tally.problems == 0 and wire_ok, getattr(opt, "report", None))
