#!/usr/bin/env python3
"""Bare runner for the browser-use 1.0.12 rebuild: harness.yaml on Fausth's Python engine, Pydantic AI's Chat
Completions wire (wire.py), the REPL tools' text step (tools.py), the history mirror (pai.py), compaction and the judge
(side.py).

    run.py replay <recording.jsonl> [--world <world.jsonl>] [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--effort high]
                [--log FILE] [--no-tools]

replay checks a recording of browser-use made by Mouseion's proxy (proxy/README.md) with the run wrapper's world log
(runs/2026-12-10-browser-use-rec1/world_tap.py; default: world.jsonl next to the recording). The copy gets the
recorded model answers and the world's raw answers (each cell's captured output and exception, finish_from_repl's
value), and builds every tool message itself (decision 32). Two verdicts come out:
  - token-identical: every chat-completions request the copy sends (agent turns, summary requests, the judge) equals
    browser-use's, JSON-normalised, and the report says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), the SDK's re-sends
    included, equals the recorded one.
Exit 0 when both hold.

live runs a task for real with --no-tools only: python answers with a fixed text (not browser-use's behaviour);
Mouseion's runners never run model-written code. Never run in Mouseion's checks.

Ported from browser-use 1.0.12 (MIT, Copyright (c) 2024 Gregor Zunic) and pydantic-ai 2.66.0 (MIT, Copyright (c)
Pydantic Services Inc.).
"""
from __future__ import annotations

import argparse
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
from mouseion_lib import chat, cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, hook_with, run_end, template_values  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402
from mouseion_lib.harness import prompt_template  # noqa: E402

import pai  # noqa: E402
import side  # noqa: E402
import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
MARKUP = re.compile(r"</?tool_call>")
FRAMING = ("Your previous response failed the application's validation (this is automated feedback, not a message "
           "from the user):\n<retry_feedback>\n{note}\n</retry_feedback>")
ARCHIVE = re.compile(r'Evidence archive \(JSON path\): ("(?:[^"\\]|\\.)*")\n')


def load(values: dict[str, str]) -> dict[str, Any]:
    return load_harness(HARNESS, values)


def values_from(system: str, workspace_message: str) -> dict[str, str]:
    """The host values a recorded first request shows: the workspace path (its JSON-quoted form in the second system
    message) and the instructions Agent(extend_system_message=…) adds after the prompt (EXTRA, "" in the pilot)."""
    v = template_values(system, prompt_template(HARNESS), multiline=["EXTRA"])
    hit = re.fullmatch(r'Workspace directory \(JSON string\): ("(?:[^"\\]|\\.)*")\. [\s\S]*', workspace_message)
    if v is None or hit is None:
        raise SystemExit("the recorded system messages are not browser-use's")
    return {"EXTRA": v["EXTRA"], "WORKSPACE": json.loads(hit.group(1))}


def set_budget(h: dict[str, Any], settings: "Settings") -> None:
    """The run's step budget (Agent.run(max_steps=…)) in the `deliver` hook's `with`."""
    hook_with(h, "deliver")["max_steps"] = settings.max_steps


class Settings:
    """Agent(...).run(...)'s settings the run wrapper writes into the world log's header."""

    def __init__(self, header: dict[str, Any]) -> None:
        self.max_steps = int(header.get("max_steps", 100))
        self.timeout_s = float(header.get("timeout_s", 1700))
        self.judge = bool(header.get("judge", True))
        self.vision = bool(header.get("use_vision", False))
        self.installed = list(header.get("installed") or [])
        self.trigger = side.Trigger(max_chars=header.get("max_context_chars"),
                                    token_threshold=header.get("compact_at_tokens"), counted=[])


# ---------------------------------------------------------------- the run, as browser-use's loop holds it

class Run:
    """BrowserLoop's and the output tools' state (loop.Session) and the history mirror. The bindings of the file's
    hooks and tools; a replay host and a live host give it the model and the world."""

    def __init__(self, h: dict[str, Any], cfg: wire.WireConfig, settings: Settings, task: str) -> None:
        self.h, self.cfg, self.settings, self.task = h, cfg, settings, task
        self.notes = wire.Notes()
        self.hist = pai.History([pai.Message("request", [pai.Part("user-prompt", task)])])
        self.requests = 0               # agent requests (run_step of the last one)
        self.finalizing = False
        self.checked_delivery = False
        self.split_step: int | None = None
        self.delivered: dict[str, Any] | None = None   # {"text", "success", "via"}
        self.reply_calls: list[pai.Part] = []          # the last response's calls
        self.results: dict[str, pai.Part] = {}         # their tool returns, by call id
        self.cursor = -1
        self.final_in_reply = False
        self.retried_in_reply = False
        self.last_context: dict[str, Any] | None = None  # the last request's {system, context} (for the judge)
        self.lines: list[str] = []      # report lines
        self.unported: list[str] = []
        self.malformed: dict[str, Any] = {}  # call id -> the validation error of an argument text that isn't an object

    # -- the response and its calls
    def took(self, reply: wire.Reply) -> None:
        self.requests += 1
        self.notes.responses.append(reply.response)
        self.hist.messages.append(reply.response)
        self.reply_calls = [p for p in reply.response.parts if p.kind == "tool-call"]
        self.results, self.cursor = {}, -1
        self.final_in_reply = self.retried_in_reply = False

    def call_of(self, tool: str, args: Any) -> pai.Part:
        """The reply's next call of `tool` with these arguments (the engine runs them in order)."""
        for i in range(self.cursor + 1, len(self.reply_calls)):
            p = self.reply_calls[i]
            if p.tool_name == tool and replays.same_arguments(p.args or "", args, empty={}):
                for j in range(self.cursor + 1, i):  # calls the engine answered itself (unknown tool, malformed)
                    self.retried_in_reply = True
                    self._engine_answered(self.reply_calls[j])
                self.cursor = i
                return p
        raise tools.Unported(f"no pending call of {tool}")

    def _engine_answered(self, p: pai.Part) -> None:
        """A call the engine answered without a binding: an unknown tool (texts.unknown_tool) or arguments that aren't
        a JSON object (texts.malformed_arguments, the host's text)."""
        if p.call_id in self.results:
            return
        if p.tool_name not in self.h["tools"]:
            content: Any = tools.unknown_tool(p.tool_name or "", list(self.h["tools"]))
        else:
            content = self.malformed.get(p.call_id, "")
        self.results[p.call_id] = pai.Part("tool-return", content, p.tool_name, p.call_id, outcome="retried")

    def settle(self) -> None:
        """The reply's tool returns into the history, in call order (Pydantic AI's graceful order: emission order)."""
        if not self.reply_calls:
            return
        for p in self.reply_calls[self.cursor + 1:]:
            self._engine_answered(p)
        req = self.hist.request()
        req.parts.extend(self.results[p.call_id] for p in self.reply_calls)
        self.reply_calls = []

    def ret(self, p: pai.Part, content: Any, text: str, ok: bool) -> dict[str, Any]:
        self.results[p.call_id] = pai.Part("tool-return", content, p.tool_name, p.call_id,
                                           outcome="success" if ok else "retried")
        return {"ok": True, "result": text} if ok else {"ok": False, "error": text}

    def error(self, p: pai.Part, content: Any) -> dict[str, Any]:
        return self.ret(p, content, tools.to_json({"error": content}), False)

    # -- tools
    def python(self, args: Any, world) -> dict[str, Any]:
        p = self.call_of("python", args)
        if self.finalizing:  # wrap_tool_execute: not run, not validated
            return self.ret(p, tools.NOT_RUN, tools.NOT_RUN, True)
        if self.final_in_reply:
            return self.ret(p, tools.TOOL_SKIPPED, tools.TOOL_SKIPPED, True)
        ok, errs = tools.validate(self.h["tools"]["python"]["input"], p.args or "")
        if ok is None:
            self.retried_in_reply = True
            return self.error(p, errs)
        cell = world.cell("exec", ok["code"], p)
        if cell is None:  # NO_TIME (the time budget, read from the recording)
            return self.ret(p, tools.NO_TIME, tools.NO_TIME, True)
        text, items = tools.python_text(cell, self.settings.installed, self.settings.vision)
        return self.ret(p, items, text, True)

    def deliver(self, tool: str, args: Any, world) -> dict[str, Any]:
        p = self.call_of(tool, args)
        if self.final_in_reply:
            return self.ret(p, tools.OUTPUT_SKIPPED, tools.OUTPUT_SKIPPED, True)
        ok, errs = tools.validate(self.h["tools"][tool]["input"], p.args or "")
        if ok is None:
            return self.error(p, errs)
        if not self.finalizing and self.split_step in (None, self.requests):
            at = self.reply_calls.index(p)
            refusal = tools.split_delivery([c.tool_name or "" for c in self.reply_calls], at)
            if refusal:
                self.split_step = self.requests
                return self.error(p, refusal)
        if tool == "finish_from_repl":
            cell = world.cell("eval", ok["expression"], p)
            err = tools.error_of(cell, self.settings.installed) if cell is not None else None
            if cell is None or err:
                return self.error(p, tools.expression_failed(err or ""))
            text = tools.unquoted(cell.value or "", ok["expression"])
        else:
            text = ok["result"]
        if not self.checked_delivery:
            problem = tools.placeholder_or_missing(text, world.exists)
            if problem and self.requests <= self.settings.max_steps:
                self.checked_delivery = True
                return self.error(p, tools.delivery_retry(problem))
        if self.retried_in_reply:
            return self.ret(p, tools.RETRY_WINS, tools.RETRY_WINS, True)
        self.final_in_reply = True
        self.delivered = {"text": text, "success": ok.get("success"), "via": tool}
        return self.ret(p, tools.FINAL, tools.FINAL, True)

    # -- hooks
    def hook_delivered(self, inp: dict[str, Any]) -> dict[str, Any]:
        """pre_request `delivered`: Pydantic AI ends the run once a step's calls are done and a delivery won."""
        self.settle()
        self.last_context = {"system": inp["system"], "context": inp["context"]}
        if self.delivered is not None:
            return decision("end", text=f"delivered with {self.delivered['via']}")
        return ALLOW

    def hook_deliver(self, inp: dict[str, Any], timed_out: bool = False) -> dict[str, Any]:
        """pre_request `deliver`: BrowserLoop.before_model_request. The step budget is the file's; the time budget is
        the clock's, which a replay reads from the recording (`timed_out`)."""
        if self.finalizing:
            return ALLOW
        by_steps = self.requests + 1 >= int(inp["with"]["max_steps"])
        if by_steps or timed_out:
            timed_out = not by_steps
            self.finalizing = True
            text = inp["with"]["text"]
            self.hist.request().parts.append(pai.Part("user-prompt", text))
            self.lines.append(f"  delivery-only turn before request {self.requests + 1} "
                              f"({'time budget, from the recording' if timed_out else 'step budget'})")
            return decision("add_context", text=text, wrap=False)
        return ALLOW

    def hook_reply(self, inp: dict[str, Any]) -> dict[str, Any]:
        """post_response `reply`: Pydantic AI's text output (on_text). A tool call written as text, or a text that is
        no answer, is not delivered: the reply stays and retry feedback follows (the markup also makes the next turns
        delivery-only); any other text ends the run."""
        r = self.notes.responses[-1]
        if any(p.kind == "tool-call" for p in r.parts):
            return ALLOW
        texts = [p.content for p in r.parts if p.kind == "text"]
        if not texts:
            raise tools.Unported("a reply with neither text nor calls")
        text = "\n\n".join(texts)
        w = inp["with"]
        note = None
        params: dict[str, Any] = {}
        if MARKUP.search(text):
            self.finalizing = True
            note = f"{w['markup']}{w['repair']}\n\nYour reply, not delivered yet:\n{text}"
            params = {"request": {"tool_choice": "required", "tools": list(tools.DELIVERY_TOOLS)}, "sticky": True}
        elif not self.checked_delivery:
            problem = tools.placeholder_or_missing(text, lambda name: False)
            if problem and self.requests <= self.settings.max_steps:
                self.checked_delivery = True
                note = tools.delivery_retry(problem)
        if note is None:
            self.delivered = {"text": text, "success": None, "via": "text"}
            return ALLOW
        framed = FRAMING.format(note=note)
        self.hist.messages.append(pai.Message("request", [pai.Part("retry-feedback", note, wire=framed)]))
        return decision("retry", keep_reply=True, text=framed, wrap=False, **params)

    def hook_stop(self, inp: dict[str, Any]) -> dict[str, Any]:
        self.last_context = {"system": inp.get("system") or self.last_context and self.last_context["system"],
                             "context": inp["context"]}
        return ALLOW

    # -- compaction
    def system_chars(self, inp: dict[str, Any]) -> int:
        """The request's instruction parts: the prompt and the workspace text (the context message)."""
        return len(inp["system"]) + sum(len(m["text"]) for m in inp["context"] if m["role"] == "system")

    def compaction_due(self, inp: dict[str, Any]) -> int | None:
        request_tools = [{"name": k, **v} for k, v in self.h["tools"].items()]
        if not self.settings.trigger.due(self.hist, self.system_chars(inp), side.tool_chars(request_tools)):
            return None
        return side.cut_of(self.hist)

    def compacted(self, cut: int, summary: str, path: str) -> dict[str, Any]:
        text = side.checkpoint_text(path, summary, self.hist, cut)
        keep = side.apply(self.hist, cut, text)
        self.notes.offset = sum(1 for m in self.hist.messages[:cut] if m.kind == "response")
        self.lines.append(f"  compaction: messages before {cut} become a checkpoint, {keep} engine message(s) kept")
        return decision("replace_context", text=text, keep=keep, wrap=False)

    # -- the judge
    def result(self) -> side.Result | None:
        if self.delivered is None:
            return None
        return side.Result("completed", self.delivered["success"], self.delivered["text"])


# ---------------------------------------------------------------- the world log

class World:
    """The run wrapper's world log: a header (Agent settings, the image's INSTALLED prefixes) and one entry per REPL
    call (exec or eval) with its raw result."""

    def __init__(self, path: Path) -> None:
        lines = [json.loads(x) for x in path.read_text("utf-8").splitlines() if x.strip()]
        self.header = lines[0].get("header") if lines and "header" in lines[0] else {}
        self.cells = [e for e in lines if "op" in e and e["op"] in ("exec", "eval")]
        self.files = {k: v for e in lines if e.get("op") == "deliver" for k, v in (e.get("files") or {}).items()}
        self.k = 0
        self.problems: list[str] = []

    def cell(self, op: str, code: str, p: pai.Part) -> tools.Cell | None:
        if self.k >= len(self.cells):
            return None
        e = self.cells[self.k]
        if e["op"] != op or e["code"] != code:
            if op == "exec":
                return None  # not run (NO_TIME); the replay checks it against the recorded tool message
            raise tools.Unported(f"the world log's next REPL call is not {op} {code[:40]!r}")
        self.k += 1
        return tools.Cell.of(e)

    def exists(self, name: str) -> bool:
        if name not in self.files:
            raise tools.Unported(f"no world record of whether {name!r} exists in the workspace")
        return bool(self.files[name])


# ---------------------------------------------------------------- replay

class Replay(Host):
    def __init__(self, path: str, world_path: str | None) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        wp = Path(world_path) if world_path else Path(path).with_name("world.jsonl")
        if not wp.exists():
            raise SystemExit(f"no world log at {wp} (decision 32: a replay needs the world's raw answers)")
        self.world = World(wp)
        first = self.chats[0]["body"]
        msgs = first["messages"]
        values = values_from(msgs[0]["content"], msgs[1]["content"])
        super().__init__(msgs[2]["content"], values)
        self.task_text = msgs[2]["content"]  # Host.user() hands the task over once
        self.h = load(values)
        self.cfg = wire.WireConfig(model=first["model"], effort=first.get("reasoning_effort", ""))
        self.settings = Settings(self.world.header)
        set_budget(self.h, self.settings)
        self.r = Run(self.h, self.cfg, self.settings, self.task_text)
        self.report = verdict.Report(f"recording: {path}", f"world: {wp}",
                                     f"lines: {len(self.lines)}; chat requests: {len(self.chats)}")
        self.tally = compare.Tally("browser-use")
        self.stream = replays.Stream(self.chats, self.tally,
                                     resend_note="the OpenAI SDK sends the same request again (x-stainless-retry-count)")
        self.attempts: list[str] = []

    def send(self, body: dict[str, Any], label: str) -> wire.Reply:
        self.stream.label = lambda n, e: f"request {n} (seq {e['seq']}, {label})"
        e, attempts = self.stream.send(body, wire.dumps(body))
        self.attempts = attempts
        return wire.parse_reply(e["resp_text"])

    def recorded_tool(self, call_id: str) -> str | None:
        for e in self.chats[self.stream.k:]:
            content = chat.tool_result(e["body"], call_id)
            if content is not None:
                return content
        return None

    # -- the engine's host
    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        body = wire.main_body(request, self.cfg, self.r.notes, deliver_only=self.r.finalizing)
        reply = self.send(body, "agent")
        self.r.took(reply)
        out = wire.to_fausth(reply)
        for c in out.get("tool_calls") or []:
            if "malformed" in c:  # json_invalid: serde_json's words, read from the recording (NOTES.md gap 9)
                recorded = self.recorded_tool(c["call_id"])
                c["parse_error"] = recorded if recorded is not None else c["parse_error"]
                self.r.malformed[c["call_id"]] = json.loads(recorded)["error"] if recorded else ""
                self.r.unported.append(f"call {c['call_id']}: its argument text isn't a JSON object; the validation "
                                       "error is read from the recording")
        return {**out, **({"attempts": self.attempts} if self.attempts else {})}

    def _fallback(self, tool: str, args: Any, why: str) -> dict[str, Any]:
        """An unported case: the tool message is read from the recording, and the report says so."""
        p = next((c for c in self.r.reply_calls[self.r.cursor + 1:] if c.tool_name == tool), None)
        content = self.recorded_tool(p.call_id) if p else None
        self.r.unported.append(f"{tool} call {p.call_id if p else '?'}: {why}; its tool message is read from the recording")
        if p is None or content is None:
            raise HostEnd(f"the recording has no result for a {tool} call ({why})")
        self.r.cursor = self.r.reply_calls.index(p)
        ok = not content.startswith('{"error":')
        return self.r.ret(p, json.loads(content)["error"] if not ok else content, content, ok)

    def tool(self, tool: str, args: Any) -> dict[str, Any]:
        try:
            if tool == "python":
                return self.r.python(args, self.world)
            return self.r.deliver(tool, args, self.world)
        except tools.Unported as e:
            return self._fallback(tool, args, str(e))

    def timed_out(self) -> bool:
        """The time budget's delivery turn: the next recorded agent request carries DELIVER_NOW before the step
        budget would (the clock is not replayed)."""
        if self.stream.k >= len(self.chats):
            return False
        last = self.chats[self.stream.k]["body"]["messages"][-1]
        return last.get("role") == "user" and last.get("content") == hook_with(self.h, "deliver")["text"]

    def compact(self, inp: dict[str, Any]) -> dict[str, Any]:
        cut = self.r.compaction_due(inp)
        if cut is None:
            return ALLOW
        reply = self.send(side.summary_body(self.r.hist, cut, self.cfg), "summary")
        summary = "".join(p.content for p in reply.response.parts if p.kind == "text")
        if not summary.strip():
            self.r.lines.append("  compaction failed (the summary is empty): the full history goes out")
            return ALLOW
        nxt = self.stream.next_body()
        hit = next((ARCHIVE.search(m["content"]) for m in (nxt or {}).get("messages", [])
                    if m.get("role") == "user" and isinstance(m.get("content"), str) and ARCHIVE.search(m["content"])), None)
        path = json.loads(hit.group(1)) if hit else str(Path(self.values["WORKSPACE"]) / ".browser-use" / "context" / "?.json")
        try:
            return self.r.compacted(cut, summary, path)
        except side.CompactionFailed as e:
            self.r.lines.append(f"  compaction failed ({e}): the full history goes out")
            return ALLOW

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "bu_delivered":
            return self.r.hook_delivered(input)
        if id == "bu_deliver":
            return self.r.hook_deliver(input, timed_out=not self.r.finalizing and self.timed_out())
        if id == "bu_compact":
            return self.compact(input)
        if id == "bu_reply":
            return self.r.hook_reply(input)
        if id == "bu_stop":
            return self.r.hook_stop(input)
        return self.tool(id, input)

    # -- after the run
    def judge(self) -> None:
        r = self.r
        if not (self.settings.judge and r.requests):
            return
        result = r.result()
        if result is None:
            raise tools.Unported("a run that ended without a delivery (its status and text)")
        ctx = r.last_context
        ask = side.cached_ask(self.task_text, result)
        request_tools = [{"name": k, "description": v["description"], "input": v["input"]} for k, v in self.h["tools"].items()]
        context_wire = wire.conversation({"messages": ctx["context"]}, r.notes)
        reply = self.send(side.cached_body(ctx["system"], context_wire, request_tools, self.cfg, ask), "judge, cached")
        if side.cached_verdict(reply):
            r.lines.append("  judge: the cached turn gave the verdict")
            return
        self.send(side.run_body(self.task_text, result, r.hist.messages, self.cfg), "judge, separate")
        r.lines.append("  judge: the cached turn gave no verdict; the separate judge request followed")


LAST: list["Replay"] = []  # the last replay's host (the static check reads its compaction counts)


def replay(path: str, opt: argparse.Namespace) -> int:
    r = Replay(path, getattr(opt, "world", None))
    LAST[:] = [r]
    rep, t = r.report, r.tally
    rep.add(f"model {r.cfg.model}, reasoning_effort {r.cfg.effort or '(none)'}; max_steps {r.settings.max_steps}, "
            f"judge {'on' if r.settings.judge else 'off'}; workspace {r.values['WORKSPACE']}")
    log = None
    ended = ""
    try:
        log = run(r.h, r)
        reason = run_end(log)
        if reason in ("harness_end", "stop"):
            r.judge()
    except HostEnd as e:
        reason, ended = "host_end", str(e)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    rep.add(*t.lines, *r.r.lines)
    for u in r.r.unported:
        rep.add(f"  not rebuilt: {u}")
    ended = ended or r.stream.ended
    complete = reason in ("harness_end", "stop")
    if complete:
        rep.add(f"the copy ends where browser-use's run does ({reason}{': ' + end_text(log) if reason == 'harness_end' else ''})")
    elif reason == "host_end":
        rep.add(f"the copy ends where the recording does: {ended}")
    else:
        t.problem(f"run stopped ({reason}){': ' + ended if ended else ''}")
        rep.add(t.lines[-1])
    if r.stream.left():
        t.problem(f"not replayed: {r.stream.left()} chat request(s)")
        rep.add(t.lines[-1])
    if r.world.k < len(r.world.cells):
        t.problem(f"not used: {len(r.world.cells) - r.world.k} REPL call(s) of the world log")
        rep.add(t.lines[-1])
    if r.stream.resent:
        rep.add(f"{r.stream.resent} request(s) re-sent after a failed answer")
    return replays.finish(rep, t, complete, r.stream.expected, r.lines, "browser-use", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    if not opt.no_tools:
        raise SystemExit("live runs only with --no-tools: Mouseion's runners never run model-written code")
    ws = str(Path.cwd() / "ws")
    values = {"EXTRA": "", "WORKSPACE": ws}
    h = load(values)
    cfg = wire.WireConfig(model=cli.model_id(opt.model, prefix=""), effort=opt.effort)
    settings = Settings({})
    task = cli.task(opt.task)
    r = Run(h, cfg, settings, task)
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    retry = lives.Retry(tries=3, statuses={lives.NO_ANSWER, 408, 409, 429, 500, 502, 503, 504}, wait=lambda n: 0.5 * 2 ** n)

    class NoWorld:
        def cell(self, op: str, code: str, p: pai.Part) -> tools.Cell | None:
            return tools.Cell("Tools are disabled in this smoke test.\n", None, None, [], None, False, "")

        def exists(self, name: str) -> bool:
            return False

    world = NoWorld()

    class Live(Host):
        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            body = wire.main_body(request, cfg, r.notes, deliver_only=r.finalizing)
            reply = wire.parse_reply(lives.post(url, wire.dumps(body), headers, retry=retry, timeout=600))
            r.took(reply)
            return wire.to_fausth(reply)

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if id == "bu_delivered":
                return r.hook_delivered(input)
            if id == "bu_deliver":
                return r.hook_deliver(input)
            if id == "bu_compact":
                return ALLOW  # the summary request isn't sent in a smoke test
            if id == "bu_reply":
                return r.hook_reply(input)
            if id == "bu_stop":
                return r.hook_stop(input)
            if id == "python":
                return r.python(input, world)
            return r.deliver(id, input, world)

    return lives.finish(run(h, Live(task, values)), opt.log)


def main(argv: list[str]) -> int:
    if argv[:1] == ["replay"]:
        p = argparse.ArgumentParser(prog="run.py replay")
        p.add_argument("recording")
        p.add_argument("--world")
        p.add_argument("--report")
        p.add_argument("--log")
        o = p.parse_args(argv[1:])
        return replay(o.recording, o)
    return cli.main(argv, __doc__, replay, live, effort="")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
