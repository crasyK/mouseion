#!/usr/bin/env python3
"""Bare runner for the Prospero 0.24.0 rebuild: harness.yaml on Fausth's Python engine, Prospero's wire (wire.py)
and its own argument repair and check, shell result, unknown-tool text and nudges (tools.py).

    run.py replay <recording.jsonl> --world <world.jsonl> [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--effort high]
                [--log FILE] [--no-tools]

replay checks a recording of the original `prospero run` made by Mouseion's proxy (proxy/README.md) with the
trial's world log (`--world`: Prospero's own session directory, events.jsonl and the shell's spill files, as
runs/2026-12-10-prospero-rec1/make_world.py writes it). The copy gets Prospero's recorded answers; a shell call's
result is rebuilt from the command's raw output (its spill file), exit status and run time; the other tools'
results come from the request that carries them. Two verdicts come out:
  - token-identical: every chat-completions request the copy sends equals Prospero's, JSON-normalised, and the
    report says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), the model listing
    `GET /v1/models` first and retries included, equals the recorded one.
Exit 0 when both verdicts hold.

Why Python: Prospero is C++ and Mouseion has no C++ engine or runner library; the Python library carries the
replay plumbing every TB entry uses, and Prospero's own pieces that the copy needs (a JSON reader that keeps number
texts and duplicate members, its validator, its byte-level shell excerpt) port to Python line for line.

live runs a task for real (never in Mouseion's checks). Tools are stubs that refuse; --no-tools answers every call
with a fixed text.

Ported from Prospero 0.24.0 (github.com/skeeto/prospero), public domain (The Unlicense).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, run  # noqa: E402
from fausth.values import canonical  # noqa: E402
from mouseion_lib import chat, cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, load as load_harness, prompt_template, run_end, template_values  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402

import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
MUTATING = ("write", "edit", "shell")
TOOK = re.compile(r"\[(?:exit code -?\d+|killed by signal \d+), after ([^\]]+)\](?:\n\[processes started[^\n]*\])?$")


def load(values: dict[str, str]) -> dict[str, Any]:
    return load_harness(HARNESS, values=values)


def values_from(system: str) -> dict[str, str]:
    """The host values a recorded system prompt shows, read against the file's prompt."""
    template = prompt_template(HARNESS)
    block = re.compile(r"\$\{if INSTRUCTIONS\}\n([\s\S]*?)\n\$\{end\}\n(\n?)")
    # the line block shown (instructions found) or left out (none: Fausth drops the blank line after it too)
    shown = block.sub(lambda m: m.group(1) + "\n" + m.group(2), template)
    for t, empty in ((shown, False), (block.sub("", template), True)):
        v = template_values(system, t, multiline=("INSTRUCTIONS",), lazy=True)
        if v is not None and (empty or v.get("INSTRUCTIONS")):
            return {**v, "INSTRUCTIONS": "" if empty else v["INSTRUCTIONS"]}
    raise SystemExit("the recorded system prompt is not the harness's prompt with some host values")


class World:
    """Prospero's session log (events.jsonl) and the shell's spill files (out/<call>.log), from the trial's home."""

    def __init__(self, path: str | None) -> None:
        self.events: list[dict[str, Any]] = []
        self.spills: dict[str, bytes] = {}
        self.sessions: list[str] = []
        if not path:
            return
        for line in Path(path).read_text("utf-8").splitlines():
            if not line.strip():
                continue
            x = json.loads(line)
            if "event" in x:
                self.events.append(x["event"])
            elif "spill" in x:
                self.spills[x["spill"]] = base64.b64decode(x["b64"])
            elif "session" in x:
                self.sessions.append(x["session"])

    def ends(self) -> dict[str, dict[str, Any]]:
        return {e["call"]: e for e in self.events if e.get("ev") == "tool.end"}

    def todos(self) -> dict[str, list[dict[str, str]]]:
        return {e["call"]: e["items"] for e in self.events if e.get("ev") == "todo"}

    def notices_before(self) -> list[list[dict[str, Any]]]:
        """The notices delivered before each request (attempt n of the turn), by request."""
        out: list[list[dict[str, Any]]] = []
        cur: list[dict[str, Any]] = []
        for e in self.events:
            if e.get("ev") == "notice":
                cur.append(e)
            elif e.get("ev") == "attempt":
                out.append(cur)
                cur = []
        return out

    def nudges(self) -> list[dict[str, Any]]:
        return [e for e in self.events if e.get("ev") == "nudge"]


class Prospero:
    """Prospero's per-session state the hooks need (Session in engine.cpp): the reply's call set and the repeat
    guard, the nudge counters, the todo list, the mutation count."""

    def __init__(self, world: World, note: list[str]) -> None:
        self.world, self.note = world, note
        self.nudges = tools.Nudges()
        self.lastset: Any = None
        self.setrepeat = 0
        self.blocked = False
        self.progressed = False
        self.after_tools = False
        self.used: set[str] = set()
        self.steps = 0
        self.reply: wire.Reply | None = None
        self.raws: dict[str, str] = {}      # call id → the model's argument text
        self.names: dict[str, str] = {}
        self.order: list[str] = []          # the reply's call ids, in order
        self.cursor = -1
        self.ends = world.ends()
        self.todo_items = world.todos()
        self.requests = 0
        self.pending_pre: list[str] = []
        self.end_turn = False

    # -- a reply
    def take_reply(self, r: wire.Reply) -> list[str]:
        self.steps += 1
        ids: list[str] = []
        for n, c in enumerate(r.calls):
            cid = tools.callid(c.id, 1, self.steps, n, ids, self.used)
            ids.append(cid)
        self.used.update(ids)
        self.reply, self.order, self.cursor = r, ids, -1
        self.raws = {cid: c.args for cid, c in zip(ids, r.calls)}
        self.names = {cid: c.name for cid, c in zip(ids, r.calls)}
        if r.calls:
            # callsethash: the set of (name, repaired arguments), order-free
            key = sorted((c.name, canonical(_plain(tools.repair(c.args)[0]))) for c in r.calls)
            self.setrepeat = self.setrepeat + 1 if key == self.lastset else 1
            self.lastset = key
            self.blocked = self.setrepeat >= 5
            self.after_tools = True
        return ids

    def current(self) -> str:
        """The call the pre_check chain is on: the guard hook, first in the chain, moves to the next call."""
        return self.order[self.cursor]

    # -- a call ended (its status as Prospero's log has it: ok, error, background, timeout, …)
    def ended(self, cid: str, tool: str, status: str) -> None:
        done = status in ("ok", "background")
        self.progressed |= done
        if done and tool in MUTATING:
            self.nudges.mutations += 1
        if tool == "todo_write" and cid in self.todo_items:
            items = self.todo_items[cid]
            if tools.todo_progress(self.nudges.todos, items):
                self.nudges.n["todo"] = 0
            self.nudges.todos = items
            self.nudges.mutations = 0

    # -- before a request: toolsdone's nudges, then deliver's notices
    def before_request(self) -> list[str]:
        out: list[str] = []
        if self.after_tools:
            self.after_tools = False
            if self.progressed:
                self.nudges.reset()
                self.progressed = False
            if self.blocked:
                self.blocked = False
                t = self.nudges.take("guard", tools.GUARD)
                if t is None:
                    self.end_turn = True
                    return out
                out.append(t)
            if self.nudges.todos and self.nudges.mutations >= tools.TODO_REMIND:
                self.nudges.mutations = 0
                t = self.nudges.take("todo_reminder", tools.REMIND)
                if t is not None:
                    out.append(t)
        notices = self.world.notices_before()
        if self.requests < len(notices):
            out += [n["text"] for n in notices[self.requests]]
        self.requests += 1
        return out

    # -- a reply without calls (finalstep)
    def stop(self) -> dict[str, Any]:
        r = self.reply
        assert r is not None
        if r.finish == "length":
            kind, text = ("continue", tools.LENGTH_VISIBLE) if wire.visible(r) else ("length", tools.LENGTH_HIDDEN)
        elif not wire.visible(r):
            kind, text = "empty", tools.EMPTY
        elif tools.announces(r.text):
            kind, text = "stop", tools.STOP
        else:
            kind, text = "todo", tools.todo_nudge_text(self.nudges.todos)
            if text is None:
                return ALLOW
        full = self.nudges.take(kind, text)
        if full is None:
            return ALLOW
        return decision("continue", text=full, wrap=False)


def _plain(v: Any) -> Any:
    """tools' JSON value as a plain one (canonical form compares it)."""
    if v is tools.MISSING:
        return None
    if isinstance(v, tools.Obj):
        return {k: _plain(x) for k, x in v}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, tools.Num):
        return float(v)
    return v


class Bindings:
    """The handlers' bindings, shared by replay and live."""

    def __init__(self, p: Prospero) -> None:
        self.p = p

    def handle(self, id: str, inp: dict[str, Any]) -> dict[str, Any] | None:
        p = self.p
        if id == "prospero_guard":
            p.cursor += 1
            cid = p.current()
            if p.blocked:
                return decision("reject", text=tools.guard_result(p.names[cid]))
            return ALLOW
        if id == "prospero_repair":
            raw = p.raws[p.current()]
            if isinstance(tools._try(raw), tools.Obj):
                return ALLOW
            obj, _ = tools.repair(raw)
            args = {} if obj is tools.MISSING else _plain_args(obj)
            return decision("modify", args=args, shown="modified", args_text=tools.wireargs(raw))
        if id == "prospero_args":
            cid = p.current()
            found = tools.issues(inp["call"]["tool"], p.raws[cid])
            if found:
                return decision("reject", text=tools.argserror(p.names[cid], p.raws[cid], found))
            return ALLOW
        if id == "prospero_stop":
            return p.stop()
        if id == "prospero_pre":
            slot = int(inp["with"]["slot"])
            if slot == 1:
                p.pending_pre = p.before_request()
                if p.end_turn:
                    return decision("end", text="the agent kept repeating the same tool calls")
            if slot <= len(p.pending_pre):
                return decision("add_context", text=p.pending_pre[slot - 1], wrap=False)
            return ALLOW
        return None

    def unknown(self, name: str) -> str:
        """An unknown tool runs no hook: the cursor moves here (the engine asks for `{host}`), and Prospero's text."""
        self.p.cursor += 1
        return tools.unknowntool(name)


def _plain_args(v: Any) -> Any:
    """Repaired arguments for the engine: numbers as JSON numbers (their text read back)."""
    if isinstance(v, tools.Obj):
        return {k: _plain_args(x) for k, x in v}
    if isinstance(v, list):
        return [_plain_args(x) for x in v]
    if isinstance(v, tools.Num):
        return json.loads(v)
    return v


# ---------------------------------------------------------------- replay

class Replay(Host):
    def __init__(self, path: str, world: str | None) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        first = self.chats[0]["body"]
        msgs = first["messages"]
        if msgs[0]["role"] != "system" or msgs[1]["role"] != "user":
            raise SystemExit("the recorded first request isn't a system message and the task")
        vals = values_from(msgs[0]["content"])
        self.h = load(vals)
        super().__init__(msgs[1]["content"], vals)
        eff = first.get("reasoning", {}).get("effort", "") if isinstance(first.get("reasoning"), dict) else ""
        self.cfg = wire.WireConfig(model=first["model"], effort=eff or first.get("reasoning_effort", ""),
                                   effort_as="reasoning.effort" if eff else "reasoning_effort")
        self.world = World(world)
        self.notes: list[str] = []
        self.p = Prospero(self.world, self.notes)
        self.bind = Bindings(self.p)
        self.report = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; chat requests: "
                                     f"{len(self.chats)}; world: {world or '(none)'}")
        self.tally = compare.Tally("prospero")
        self.stream = replays.Stream(self.chats, self.tally, resend_note="Prospero sends the same request again")
        self.ended = ""
        self.shell_rebuilt = 0
        self.shell_other = 0
        self.results_recorded = 0

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        b = wire.body(request, self.cfg)
        e, attempts = self.stream.send(b, wire.dumps(b))
        r = wire.parse(e["resp_text"])
        ids = self.p.take_reply(r)
        return {**wire.to_fausth(r, ids), **({"attempts": attempts} if attempts else {})}

    def tool(self, name: str, args: Any) -> dict[str, Any]:
        cid = self.p.current()
        end = self.p.ends.get(cid)
        recorded = chat.tool_result(self.stream.next_body(), cid)
        if name == "shell" and end is not None and end.get("spill") and "exit" in end \
                and end.get("status") in ("ok", "error"):
            sid_dir = self.world.sessions[0] if self.world.sessions else ""
            data = self.world.spills.get(end["spill"])
            if data is not None:
                # The run time is a clock reading (host-side): the job's own, which only the logged text shows (the
                # event's `ms` runs from the call's start to the log line and can be 1 ms more).
                m = TOOK.search(end.get("text", ""))
                text = tools.shellresult(data, f"{sid_dir}/{end['spill']}",
                                         tools.ShellEnd(code=int(end["exit"]), ms=int(end.get("ms", 0)),
                                                        took=m.group(1) if m else ""))
                self.shell_rebuilt += 1
                self.p.ended(cid, name, end["status"])
                return {"ok": True, "result": text}
        if recorded is None:
            self.ended = f"the recording has no result for call {cid} ({name}): Prospero's run ended after this reply"
            raise HostEnd(self.ended)
        if name == "shell":
            self.shell_other += 1
        self.results_recorded += 1
        self.p.ended(cid, name, (end or {}).get("status", "ok"))
        return {"ok": True, "result": recorded}

    def host_text(self, name: str, tool: str, args: str) -> str:
        return self.bind.unknown(tool)

    def call(self, id: str, input: Any) -> dict[str, Any]:
        handled = self.bind.handle(id, input)
        if handled is not None:
            return handled
        return self.tool(id, input)


def replay(path: str, opt: argparse.Namespace) -> int:
    r = Replay(path, opt.world)
    rep, t = r.report, r.tally
    rep.add(f"model {r.cfg.model}, effort {r.cfg.effort or '(none)'} as {r.cfg.effort_as}; host values: " +
            ", ".join(f"{k}={v!r}" for k, v in r.values.items() if k != "INSTRUCTIONS") +
            f", INSTRUCTIONS {len(r.values.get('INSTRUCTIONS', ''))} chars")
    log = None
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    rep.add(*t.lines)
    complete = reason in ("stop", "harness_end")
    if reason == "stop":
        rep.add("the copy ends where Prospero's turn does: a reply without calls and no nudge left (stop)")
    elif reason == "harness_end":
        rep.add("the copy ends where Prospero's turn does: the repeat guard's last nudge was spent (harness_end)")
    elif reason == "host_end":
        rep.add(f"the copy ends where the recording does: {r.ended or r.stream.ended}")
    else:
        t.problem(f"run stopped ({reason}){': ' + r.ended if r.ended else ''}")
        rep.add(t.lines[-1])
    if r.stream.left():
        t.problem(f"not replayed: {r.stream.left()} chat request(s)")
        rep.add(t.lines[-1])
    if r.stream.resent:
        rep.add(f"{r.stream.resent} request(s) re-sent after a failed answer")
    rep.add(f"tool results: {r.shell_rebuilt} shell result(s) rebuilt from their raw output, "
            f"{r.results_recorded} taken from the recording ({r.shell_other} of them shell)")
    # the nudges Prospero logged against the copy's
    mine = [e for e in (log.entries if log else []) if e.get("type") == "hook" and e.get("hook") in ("nudge",)
            and e.get("decision") == "continue"]
    theirs = [n for n in r.world.nudges() if n.get("kind") in ("todo", "stop", "empty", "length", "continue")]
    if r.world.events:
        if [m["text"] for m in mine] != [n["text"] for n in theirs]:
            t.problem(f"stop nudges differ from Prospero's log: copy {len(mine)}, Prospero {len(theirs)}")
            rep.add(t.lines[-1])
        elif theirs:
            rep.add(f"stop nudges as in Prospero's log: {', '.join(n['kind'] for n in theirs)}")
        kinds = sorted({n.get("kind") for n in r.world.nudges()} - {"todo", "stop", "empty", "length", "continue"})
        if kinds:
            rep.add(f"other nudges in Prospero's log: {', '.join(kinds)}")
    # The model listing Prospero asks for before its first request (discover), then the chat requests.
    expected = [("GET", "/v1/models", "")] + r.stream.expected if complete or r.stream.expected else r.stream.expected
    rep.add(verdict.token(t.problems, complete, t.same_bytes, t.compared, what="chat requests"))
    lines = [e for e in r.lines]
    wire_ok, out = verdict.wire_sequence(expected, recording.sequence(lines), complete, "prospero")
    rep.add(*out)
    cli.write_log(getattr(opt, "log", None), log, "")
    return rep.finish(t.problems == 0 and wire_ok, getattr(opt, "report", None))


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    vals = {"CWD": os.getcwd(), "HOME": os.path.expanduser("~"), "SCRATCH": "/tmp/prospero-live",
            "MEMDIR": os.path.expanduser("~/.local/state/prospero/memory/live"), "INSTRUCTIONS": ""}
    h = load(vals)
    cfg = wire.WireConfig(model=cli.model_id(opt.model), effort=opt.effort or "high")
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {os.environ.get(opt.key_env, '')}", "User-Agent": "prospero/0.24.0",
               "Accept": "text/event-stream", "Content-Type": "application/json"}
    p = Prospero(World(None), [])
    bind = Bindings(p)

    class Live(Host):
        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            b = wire.body(request, cfg)
            r = wire.parse(lives.post(url, wire.dumps(b), headers, retry=lives.Retry(tries=3), timeout=1800))
            return wire.to_fausth(r, p.take_reply(r))

        def host_text(self, name: str, tool: str, args: str) -> str:
            return bind.unknown(tool)

        def call(self, id: str, input: Any) -> dict[str, Any]:
            handled = bind.handle(id, input)
            if handled is not None:
                return handled
            p.ended(p.current(), id, "ok")
            if opt.no_tools:
                return {"ok": True, "result": "Tools are disabled in this smoke test."}
            return {"ok": True, "result": "This runner does not run tools."}

    return lives.finish(run(h, Live(cli.task(opt.task), vals)), opt.log)


def main(argv: list[str]) -> int:
    def extra(p: argparse.ArgumentParser) -> None:
        p.add_argument("--world", help="the trial's world log (make_world.py)")
    return cli.main(argv, __doc__, replay, live, effort="high", replay_options=extra)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
