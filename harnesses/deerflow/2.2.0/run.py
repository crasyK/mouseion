#!/usr/bin/env python3
"""Bare runner for the DeerFlow 2.2.0 rebuild (bytedance/deer-flow v2.2.0, its lead agent through the embedded
DeerFlowClient): harness.yaml and summary.yaml on Fausth's Python engine, the wire as PatchedChatDeepSeek sends it
(wire.py), DeerFlow's middleware logic in four host handlers (ported in deerflow.py), the tools from the world log.

    run.py replay <recording.jsonl> [--world <world log>] [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--log FILE] [--no-tools]

replay checks a recording of DeerFlow (runs/2026-12-10-deerflow-rec1: deerflow_run.py in the trial's container) made
by Mouseion's proxy (proxy/README.md) with the trial's world log (default: <recording>.world.jsonl beside it): the
launcher's start line (question, thread id), its state lines (DeerFlow's random message ids, which its artifact
handles hash), the SearXNG stand-in's exchanges. The copy gets the model's recorded answers and the search's recorded
answers and makes every request itself: the main requests and the summary requests in their recorded order. Two
verdicts:
  - token-identical: every chat-completions request the copy builds equals DeerFlow's, JSON-normalised, and the
    report says which are also the same bytes;
  - wire-identical: the copy's request sequence (method, path, body) equals the recorded one.
Exit 0 when both verdicts hold.

The world's tools: web_search from the stand-in's recorded answers (DeerFlow's SearxngClient pages through them as it
does live); web_fetch answers the Jina client's error for a failed name lookup, the
lookup's own text from the world log's `dns_probe` (the trial has no DNS: NOTES.md); read_file reads the
outputs the budget wrote (the copy keeps them) and the skill files DeerFlow ships that a recording read (kept in
research/deerflow-versions/skills/); any other tool, argument shape or failure stops the copy ("not
covered").

live runs a question for real with the tools refusing (Mouseion never runs a live world from its runners);
--no-tools answers every call with a fixed text. Never run in Mouseion's checks.

Ported from DeerFlow (MIT License, Copyright (c) 2025 Bytedance Ltd. and/or its affiliates) and LangChain (MIT).
"""
from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import sys
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from fausth.launch import final_text, harness_binding  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, run_end  # noqa: E402
from mouseion_lib.harness import hook_with, load as load_harness  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402

import deerflow as df  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
JINA_ERROR = "Error: Request to Jina API failed: ConnectError: {dns}"   # JinaClient.crawl's error after a failed lookup
SEARCH_BASE = "/search"
MAX_PAGES = 5          # SearxngClient._MAX_PAGES
MAX_RESULTS = 5        # the config's web_search max_results
READ_FILE_MAX = 50000  # sandbox.read_file_output_max_chars
SKILLS_MOUNT = "/mnt/skills/public/"   # skills.container_path + /public
SKILLS_DIR = HERE.parents[2] / "research" / "deerflow-versions" / "skills" / "public"   # DeerFlow 2.2.0's files, as shipped
REMINDER = "<system-reminder>\n<current_date>{date}</current_date>\n</system-reminder>"


class NotCovered(InfraFailure):
    """A path of DeerFlow the copy doesn't rebuild (the report names it)."""


class World:
    """The trial's world log: the start line, DeerFlow's message ids, the search stand-in's exchanges."""

    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.start = next((e for e in entries if e.get("kind") == "start"), {})
        self.end = next((e for e in entries if e.get("kind") == "end"), {})
        self.searches = [e for e in entries if e.get("kind") == "search"]
        self.used: set[int] = set()
        self.ids: list[list[Any]] = []          # [id, type, tool_call_id], every id once, in first appearance
        seen: set[str] = set()
        for e in entries:
            if e.get("kind") == "state":
                for row in e["ids"]:
                    if row[0] not in seen:
                        seen.add(row[0])
                        self.ids.append(row)
        self.tool_ids = {row[2]: row[0] for row in self.ids if row[1] == "tool" and row[2]}
        self.ai_ids = [row[0] for row in self.ids if row[1] == "ai"]

    def search(self, path: str) -> str:
        for i, e in enumerate(self.searches):
            if i not in self.used and e.get("path") == path:
                self.used.add(i)
                if str(e.get("status")) != "200":
                    raise NotCovered(f"the search stand-in answered {e.get('status')} for {path}")
                return e["resp_text"]
        raise NotCovered(f"no search in the world log for {path}")

    def left(self) -> int:
        return len(self.searches) - len(self.used)


class DeerFlow(Host):
    """One DeerFlow run: the Fausth host whose model answers come from `model_answer` and whose tools from `world`."""

    def __init__(self, h: dict[str, Any], question: str, date: str, thread_id: str, ids: World | None,
                 model_answer: Callable[[DeerFlow, dict[str, Any]], dict[str, Any]],
                 tools: Callable[[str, Any], str]) -> None:
        super().__init__(question, {"DF_DATE": date})
        self.h = h
        self.question = question
        self.framed = df.frame_untrusted_text(question)
        self.model_answer, self.tools = model_answer, tools
        self.world = ids
        ctx = hook_with(h, "context")
        self.summarizer = df.Summarizer(ctx["summary_prompt"], ctx["trigger_tokens"], ctx["keep_messages"],
                                        ctx["trim_tokens_to_summarize"])
        self.registry = df.Registry(thread_id)
        self.files: dict[str, str] = {}          # the thread's outputs the budget wrote: virtual path -> text
        first = ids.ids[:2] if ids else []
        reminder_id = first[0][0] if len(first) > 0 else None
        user_id = first[1][0] if len(first) > 1 else None
        # DynamicContextMiddleware's reminder (a system message in the state, its id the message's; the user's
        # message takes `<id>__user`) and the user's raw message (ThreadDataMiddleware names it "user-input")
        self.state: list[df.Msg] = [
            df.Msg("system", REMINDER.format(date=date), id=reminder_id, dynamic_reminder=True),
            df.Msg("human", question, id=user_id, name="user-input"),
        ]
        self.summary: str | None = None
        self.skills: list[dict[str, str]] = []   # DurableContextMiddleware's skill_context channel
        self.replies = 0                          # the main run's model calls
        self.ai_n = 0
        self.pending: list[dict[str, Any]] = []   # the last reply's calls not yet answered
        self.in_summary = False
        self.summaries = 0
        self.notes: list[str] = []

    # -- the model
    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        if self.in_summary:
            return self.model_answer(self, request)
        reply, out = self.model_answer(self, request)
        self.replies += 1
        calls = [df.tool_call(c["tool"], c["args"], c["call_id"]) for c in out.get("tool_calls") or []]
        ai_id = self.world.ai_ids[self.ai_n] if self.world and self.ai_n < len(self.world.ai_ids) else None
        self.ai_n += 1
        self.state.append(df.Msg("ai", reply.text, id=ai_id, tool_calls=calls, usage_total=reply.usage_total,
                                 model_provider=reply.model_provider, reasoning=reply.reasoning))
        self.pending = list(out.get("tool_calls") or [])
        return out

    # -- tools and handlers
    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "df_frame":
            return decision("replace", text=self.framed)
        if id == "df_tool_output":
            return self.tool_output(input)
        if id == "df_context":
            return self.context(input)
        if id == "df_recursion":
            calls = input["reply"].get("tool_calls") or []
            if calls and self.replies >= int(input["with"]["model_calls"]):
                return decision("end", text="GraphRecursionError: recursion limit of 100 reached without hitting a "
                                            "stop condition (in the 7th model call's after_model chain)")
            return ALLOW
        return {"ok": True, "result": self.tools(id, input)}

    def tool_output(self, input: dict[str, Any]) -> dict[str, Any]:
        w = input["with"]
        tool = input["call"]["tool"]
        if not self.pending or self.pending[0]["tool"] != tool:
            raise NotCovered(f"a result of {tool} the copy can't place among the reply's calls")
        c = self.pending.pop(0)
        r = input["result"]
        if not r.get("ok"):
            raise NotCovered(f"{tool} failed: {r.get('error')}")
        text = r["result"] if isinstance(r["result"], str) else json.dumps(r["result"])
        new = text
        if tool in w["remote_content_tools"]:
            new = df.neutralize_untrusted_tags(new)
        cfg = df.OutputConfig(externalize_min_chars=int(w["externalize_min_chars"]),
                              exempt_tools=tuple(w["exempt_tools"]))
        budgeted = df.budget_content(new, tool_name=tool, tool_call_id=c["call_id"], config=cfg, files=self.files)
        if budgeted is not None:
            new = budgeted
        tid = self.world.tool_ids.get(c["call_id"]) if self.world else None
        args = c.get("args") if isinstance(c.get("args"), dict) else {}
        self.state.append(df.Msg("tool", new, id=tid, name=tool, tool_call_id=c["call_id"],
                                 skill_entry=df.skill_read_entry(tool, args.get("path"), new)))
        return ALLOW if new == text else decision("replace", text=new, wrap=False)

    def context(self, input: dict[str, Any]) -> dict[str, Any]:
        w = input["with"]
        ctx = input["context"]
        if len(ctx) != len(self.state) - 1:
            raise NotCovered(f"the conversation ({len(ctx)} messages) and DeerFlow's state ({len(self.state)}) "
                             "differ: a message DeerFlow writes otherwise")
        index = {id(m): i for i, m in enumerate(self.state[1:])}
        # ArtifactCaptureMiddleware, DurableContextMiddleware's capture (skill reads still in the state, merged into
        # skill_context), then DeerFlowSummarizationMiddleware (before_model order)
        self.registry.before_model(self.state)
        self.skills = df.merge_skill_context(self.skills, [m.skill_entry for m in self.state if m.skill_entry])
        met, total = self.summarizer.should_summarize(self.state, self.summary)
        if met:
            part = self.summarizer.partition(self.state)
            if part is not None:
                to_sum, preserved = part
                text = self.summarizer.summarize(to_sum, self.summary, lambda p: self.ask_summary(w, p))
                if text is not None:
                    self.notes.append(f"  summary before model call {self.replies + 1}: {len(to_sum)} messages "
                                      f"summarized at {total} counted tokens, {len(preserved)} kept")
                    self.state, self.summary = preserved, text
                    if self.state[0].kind != "system" or not self.state[0].dynamic_reminder:
                        raise NotCovered("the reminder isn't the state's first message after the summary")
        durable = df.render_durable_context_data(self.summary, self.registry.entries, self.skills)
        if not durable:
            return ALLOW
        msgs: list[dict[str, Any]] = [{"role": "user", "text": durable, "transient": "request"}]
        msgs += [{"keep": index[id(m)]} for m in self.state[1:]]
        system = input["system"]
        if not system.endswith(w["contract"]):
            system += w["contract"]
        return decision("replace_context", messages=msgs, system=system)

    def ask_summary(self, w: dict[str, Any], prompt: str) -> str | None:
        """One summary request: summary.yaml launched on the prompt; the answer's text stripped, None when blank."""
        box: dict[str, str] = {}

        def answer(log: Any) -> dict[str, Any]:
            box["text"] = final_text(log)
            return ALLOW
        self.in_summary = True
        self.summaries += 1
        try:
            harness_binding(self, lambda i: prompt, harness=lambda i: w["harness"], values=self.values,
                            answer=answer)({"with": w})
        finally:
            self.in_summary = False
        text = box.get("text", "").strip()
        return text or None


# ---------------------------------------------------------------- the world's tools

def search_path(query: str, pageno: int, time_range: str | None) -> str:
    params: dict[str, Any] = {"q": query, "format": "json", "language": "auto", "pageno": pageno}
    if time_range is not None:
        params["time_range"] = time_range
    return f"{SEARCH_BASE}?{urlencode(params)}"


def world_tools(world: World, host_files: Callable[[], dict[str, str]]) -> Callable[[str, Any], str]:
    def tools(name: str, args: Any) -> str:
        if not isinstance(args, dict):
            raise NotCovered(f"{name} with arguments that aren't an object")
        if name == "web_search":
            if set(args) - {"query", "time_range"} or not isinstance(args.get("query"), str):
                raise NotCovered(f"web_search with arguments {args!r}")
            tr = args.get("time_range")
            collected: list[dict[str, Any]] = []
            seen: set[str] = set()
            for pageno in range(1, MAX_PAGES + 1):     # SearxngClient.search
                rows = df.searxng_rows(json.loads(world.search(search_path(args["query"], pageno, tr))))
                if not rows:
                    break
                added = 0
                for row in rows:
                    key = str(row.get("url") or row.get("title") or "")
                    if key and key in seen:
                        continue
                    seen.add(key)
                    collected.append(row)
                    added += 1
                    if len(collected) >= MAX_RESULTS:
                        return df.web_search_text(collected)
                if added == 0:
                    break
            return df.web_search_text(collected)
        if name == "web_fetch":
            if set(args) != {"url"} or not isinstance(args["url"], str):
                raise NotCovered(f"web_fetch with arguments {args!r}")
            dns = world.start.get("dns_probe")
            if not dns:
                raise NotCovered("web_fetch in a run whose world log has no dns_probe (or whose lookup resolved)")
            return JINA_ERROR.format(dns=dns)
        if name == "read_file":
            if set(args) - {"path", "description"} or not isinstance(args.get("path"), str):
                raise NotCovered(f"read_file with arguments {args!r} (a line range isn't covered)")
            files = host_files()
            if args["path"] in files:
                return df.truncate_read_file_output(files[args["path"]], READ_FILE_MAX)
            if args["path"].startswith(SKILLS_MOUNT):   # a skill DeerFlow ships (the prompt's <available_skills>)
                rel = posixpath.normpath(args["path"][len(SKILLS_MOUNT):])
                skill = SKILLS_DIR / rel
                if rel.startswith("..") or rel.startswith("/") or not skill.is_file():
                    raise NotCovered(f"read_file of {args['path']!r}, a skill file the copy doesn't keep")
                return df.truncate_read_file_output(skill.read_text("utf-8"), READ_FILE_MAX)
            raise NotCovered(f"read_file of {args['path']!r}, which the budget didn't write")
        raise NotCovered(f"a call of {name} (not covered)")
    return tools


# ---------------------------------------------------------------- replay

def replay(path: str, opt: argparse.Namespace) -> int:
    world_path = opt.world or str(Path(path).with_suffix("")) + ".world.jsonl"
    if not Path(world_path).exists():
        raise SystemExit(f"no world log at {world_path} (--world)")
    lines = recording.read_lines(path)
    chats = recording.requests(lines, suffix="/chat/completions")
    if not chats:
        raise SystemExit("no chat-completions request in the recording")
    entries = [json.loads(x) for x in Path(world_path).read_text("utf-8").splitlines() if x.strip()]
    world = World(entries)
    start = world.start
    first = chats[0]["body"]
    model = first["model"]
    m = re.search(r"<current_date>(.*?)</current_date>\n</system-reminder>$", first["messages"][0]["content"])
    if not m:
        raise SystemExit("the first request's system prompt has no date reminder at its end")
    date = m.group(1)
    question = start.get("question")
    thread_id = start.get("thread_id")
    rep = verdict.Report(f"recording: {path}", f"world log: {world_path}",
                         f"lines: {len(lines)}; chat requests: {len(chats)}; searches: {len(world.searches)}")
    if not isinstance(question, str) or not thread_id:
        raise SystemExit("the world log's start line has no question or thread id (recordings before the "
                         "re-recording don't: README)")
    if first["messages"][1].get("content") != df.frame_untrusted_text(question):
        rep.add("the first request's user message isn't the world log's question, framed")
    tally = compare.Tally("DeerFlow")
    stream = replays.Stream(chats, tally)
    h = load_harness(HARNESS, values={"DF_DATE": date})

    def model_answer(host: DeerFlow, request: dict[str, Any]):
        b = wire.body(request, model, user_input=host.framed)
        e, attempts = stream.send(b, wire.dumps(b))
        status = int(e.get("status") or 0)
        if status != 200 or e.get("error") or e.get("client_disconnected"):
            raise NotCovered(f"seq {e.get('seq')}: HTTP {status or e.get('error') or 'no answer'}: DeerFlow's "
                             "retries and error fallback aren't rebuilt")
        try:
            reply = wire.parse(e.get("resp_text") or "")
            out = wire.to_fausth(reply)
        except wire.AnswerError as err:
            raise NotCovered(f"seq {e.get('seq')}: {err}") from None
        if attempts:
            out["attempts"] = attempts
        return out if host.in_summary else (reply, out)

    host: DeerFlow | None = None
    host = DeerFlow(h, question, date, thread_id, world, model_answer,
                    world_tools(world, lambda: host.files if host else {}))
    complete = True
    problem = ""
    log = None
    try:
        log = run(h, host)
        reason = run_end(log)
    except NotCovered as e:
        reason, problem = "not covered", str(e)
    except HostEnd as e:
        reason, problem = "host_end", str(e)
    except Exception as e:  # noqa: BLE001
        reason, problem = "error", f"{type(e).__name__}: {e}"
    rep.add(*tally.lines)
    rep.add(*host.notes)
    if reason == "stop":
        rep.add("the copy ends where the run does (a reply without calls)")
    elif reason == "harness_end":
        rep.add(f"the copy ends where the run does ({end_text(log)})")
    elif reason == "host_end" and stream.ended:
        rep.add(f"the copy ends where the recording does: {stream.ended}")
        complete = False
    else:
        tally.problem(f"run stopped ({reason}){': ' + problem if problem else ''}")
        rep.add(tally.lines.pop())
        complete = False
    if stream.left():
        tally.problem(f"not replayed: {stream.left()} chat request(s)")
        rep.add(tally.lines.pop())
    if world.left() and complete:
        tally.problem(f"searches in the world log the copy never made: {world.left()}")
        rep.add(tally.lines.pop())
    end_error = world.end.get("error") or ""
    if end_error:
        rep.add(f"DeerFlow's run ended with: {end_error[:200]}")
    rep.add(f"summary requests: {host.summaries}; artifact handles: {len(host.registry.entries)}; "
            f"outputs written: {len(host.files)}")
    return replays.finish(rep, tally, complete, stream.expected, lines, "DeerFlow", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    import datetime
    import uuid
    now = datetime.datetime.now()
    date = now.strftime("%Y-%m-%d, %A")
    h = load_harness(HARNESS, values={"DF_DATE": date})
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    retry = lives.Retry(tries=3, statuses={lives.NO_ANSWER, 408, 409, 429} | lives.SERVER_ERRORS,
                        wait=lambda n: min(8.0, 0.5 * 2 ** n))
    model = cli.model_id(opt.model)

    def model_answer(host: DeerFlow, request: dict[str, Any]):
        b = wire.dumps(wire.body(request, model, user_input=host.framed))
        reply = wire.parse(lives.post(url, b, headers, retry=retry, timeout=3600))
        out = wire.to_fausth(reply)
        return out if host.in_summary else (reply, out)

    def tools(name: str, args: Any) -> str:
        if opt.no_tools:
            return "Tools are disabled in this smoke test."
        raise InfraFailure("Mouseion's runner doesn't run DeerFlow's tools here.")

    host = DeerFlow(h, cli.task(opt.task), date, str(uuid.uuid4()), None, model_answer, tools)
    return lives.finish(run(h, host), opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, replay_options=lambda p: p.add_argument("--world"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
