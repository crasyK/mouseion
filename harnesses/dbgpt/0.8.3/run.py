#!/usr/bin/env python3
"""Bare runner for the DB-GPT 0.8.3 rebuild: harness.yaml on Fausth's Python engine, the agent's memory and tool runs
around it (tools.py), DB-GPT's wire through the OpenAI SDK (wire.py).

    run.py replay <recording.jsonl> [--world <world log>] [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--log FILE] --no-tools

replay checks a recording of DB-GPT made by Mouseion's proxy (proxy/README.md) with the world log its launcher wrote
(runs/2026-12-10-dbgpt-rec1/mouseion_dbgpt.py; default: <recording>.world.jsonl next to the recording). The copy
gets the model's recorded answers and the connector's recorded answers; it builds every request itself (the
database block, the memory's messages, the tool results of sql_query and terminate, the failure texts), and the
datasource summaries' embedding texts. Two verdicts come out:
  - token-identical: every chat-completions request the copy sends equals DB-GPT's, JSON-normalised, and the report
    says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body) equals the recorded one: the
    chat requests in order (resends included), and the embedding requests of the datasource summaries, which DB-GPT
    sends from parallel threads, each matched by its content to one the copy builds.
A task of several questions is one Fausth run per question over the same recording (one conversation: the earlier
questions and answers come first in the later requests). Exit 0 when both verdicts hold.

live runs one question for real with --no-tools only: every call is answered with a fixed text and the run ends after
the first reply (Mouseion's runners never run model-written SQL on this machine). Never run in Mouseion's checks.

Ported from DB-GPT 0.8.3 (MIT License, Copyright (c) 2023 magic.chen).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, run  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.harness import decision, end_text, hook_with, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402

import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
META = ("intention", "thought")   # _build_openai_tools' additions to every tool's parameters


def load(database: str) -> dict[str, Any]:
    h = load_harness(HARNESS, {"DATABASE": database})
    w = hook_with(h, "reply")
    tools.EMPTY_REPLY, tools.NO_STEP, tools.EMPTY_RESULT = w["empty_reply"], w["no_step"], w["empty_result"]
    tools.SNAPSHOT_DIR = hook_with(h, "step")["snapshot_dir"]
    return h


def declared(h: dict[str, Any]) -> dict[str, list[str]]:
    """Each tool's own arguments (the ToolPack drops the others)."""
    return {n: [k for k in (t.get("input") or {}).get("properties", {}) if k not in META]
            for n, t in h["tools"].items()}


# ---------------------------------------------------------------- one question: ToolCallingReActAgent.generate_reply

class Agent(Host):
    """The agent's state for one question (its memory, its round counter) and the bindings of the file's hooks. A
    replay host and a live host give it the model and the tools."""

    def __init__(self, h: dict[str, Any], question: str, conv_uid: str, history: list[tuple[str, str]]) -> None:
        super().__init__(question)
        self.h = h
        self.question = question
        self.dialogue = history
        self.step_with = hook_with(h, "step")
        self.max_rounds = hook_with(h, "reply")["max_retry_count"]
        self.memory = tools.Memory(conv_uid, size=self.step_with["buffer_size"])
        self.declared = declared(h)
        self.counter = 0
        self.ended = ""
        self.final: str | None = None
        self.reply: wire.Reply | None = None
        self.notes: list[str] = []
        self.outs: list[tools.Out] = []      # the outputs of the calls the engine ran for the last reply
        self.unfinished = False              # a reply whose round the next pre_request finishes

    def fill(self, key: str, **v: str) -> str:
        t = self.step_with[key]
        for k, x in v.items():
            t = t.replace("{" + k + "}", x)
        return t

    def messages(self) -> list[dict[str, str]]:
        """The dialogue's earlier turns, then the memory: the earlier turns are the run's history (the session's
        earlier runs, Fausth 0.7.7 §13.3), which `replace_context` keeps by index."""
        msgs: list[dict[str, str]] = []
        for q, a in self.dialogue:
            msgs += [{"role": "user", "text": q}, {"role": "assistant", "text": a}]
        return msgs + self.memory.messages()

    def session(self) -> dict[str, Any] | None:
        """The conversation's earlier questions with DB-GPT's final answers, as the session's earlier runs."""
        if not self.dialogue:
            return None
        return {"id": self.memory.conv_uid, "position": len(self.dialogue) + 1,
                "runs": [{"task": q, "answer": a} for q, a in self.dialogue]}

    def budget(self, system: str, msgs: list[dict[str, str]]) -> None:
        """ContextManager.manage_context: the copy rebuilds only the normal state (no compaction). cl100k_base has
        at most one token per UTF-8 byte, so a context of fewer bytes than the warning threshold is normal."""
        limit = self.step_with["context_budget"] * self.step_with["warning_threshold"]
        n = len(system.encode()) + sum(len(m["text"].encode()) for m in msgs)
        if n < limit:
            return
        self.context_state(n, limit)

    def context_state(self, n: int, limit: float) -> None:
        raise tools.Unported(f"a context of {n} bytes may pass the warning threshold ({limit:.0f} tokens)")

    def on_step(self, inp: dict[str, Any]) -> dict[str, Any]:
        if self.unfinished:
            self.unfinished = False
            done = self.finish_round()
            if done is not None:
                return done
        if self.ended:
            return decision("end", text=self.ended)
        msgs = self.messages()
        self.budget(inp.get("system") or "", msgs)
        kept: list[dict[str, Any]] = [{"keep": i} for i in range(2 * len(self.dialogue))]
        mine = msgs[2 * len(self.dialogue):] + [{"role": "user", "text": self.fill("question", question=self.question)}]
        return decision("replace_context", messages=kept + mine)

    def run_calls(self, text: str, calls: list[dict[str, Any]], run: Any = None) -> tools.Out:
        raise NotImplementedError

    def on_reply(self, inp: dict[str, Any]) -> dict[str, Any]:
        """The ToolPack's calls of the reply, native or one text ReAct step, run by the engine as the decision's
        `call` (Fausth 0.7.7 §5.4: logged as calls, not rendered); the next pre_request finishes the round with their
        outputs. A name the ToolPack doesn't know never runs (its failure is the handler's)."""
        r = self.reply
        assert r is not None
        planned: list[dict[str, Any]] = []

        def plan(name: str, args: dict[str, Any], declared: dict[str, list[str]], *rest: Any) -> tools.Out:
            if not name or name not in declared:
                return tools.run_tool(name, args, declared, *rest)
            planned.append({"tool": name, "input": args})
            return tools.Out(True, "")
        self.run_calls(r.text, r.calls, plan)
        self.outs = []
        self.unfinished = True
        return decision("retry", **({"call": planned} if planned else {}))

    def finish_round(self) -> dict[str, Any] | None:
        """The round after its calls ran: the action output from their outputs, `verify`, the memory fragment; an
        `end` when the agent is done."""
        r = self.reply
        assert r is not None
        outs = iter(self.outs)

        def ran(name: str, args: dict[str, Any], declared: dict[str, list[str]], *rest: Any) -> tools.Out:
            if not name or name not in declared:
                return tools.run_tool(name, args, declared, *rest)
            return next(outs)
        out = self.run_calls(r.text, r.calls, ran)
        check, reason = tools.verify(out)
        self.memory.write(self.question, r.text, out, check, reason, self.counter)
        n = self.counter + 1
        if check:
            self.notes.append(f"  round {n}: {out.action}{' (terminate)' if out.terminate else ''}")
            if out.terminate:
                self.final = out.content
                return decision("end", text=f"terminate after round {n}")
        else:
            self.notes.append(f"  round {n}: {out.action or 'no action'} fails: {(reason or '').splitlines()[0][:120]}")
        self.counter += 1
        if self.counter >= self.max_rounds:
            self.ended = f"AGENT_STEP_LIMIT: reached {self.max_rounds} steps without completing the task"
            return decision("end", text=self.ended)
        return None

    def run_tool(self, name: str, args: dict[str, Any]) -> tools.Out:
        raise NotImplementedError

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "dg_step":
            return self.on_step(input)
        if id == "dg_reply":
            return self.on_reply(input)
        if id in self.declared:
            # A tool's binding: the ToolPack's run_tool (undeclared arguments dropped, failure markers).
            out = self.run_tool(id, input)
            self.outs.append(out)
            return {"ok": True, "result": out.content} if out.success else {"ok": False, "error": out.content}
        raise HostEnd(f"no binding {id}")


# ---------------------------------------------------------------- replay

class Session:
    """What lives across the questions of one recording: the request stream, the world log."""

    def __init__(self, path: str, world_path: str) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        self.embeds = recording.requests(self.lines, suffix="/embeddings")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        entries = [json.loads(x) for x in Path(world_path).read_text("utf-8").splitlines() if x.strip()]
        self.world = tools.WorldLog(entries)
        start = next(e for e in entries if e["kind"] == "launcher" and e.get("step") == "start")
        self.db = next(e for e in entries if e["kind"] == "launcher" and e.get("step") == "datasource")["db"]
        self.cfg = wire.WireConfig(model=start["model"])
        self.tally = compare.Tally("DB-GPT")
        self.sdk_tries = 0    # the SDK's own resends of the current create call (max_retries 2)
        self.llm_tries = 0    # _thinking_native's tries of the current round (3)
        self.failed = ""

        def final(e: dict[str, Any]) -> bool:
            """Whether DB-GPT goes on after this recorded answer instead of sending the same request again."""
            status = int(e.get("status") or 0)
            if status == 200 and not e.get("error") and not e.get("client_disconnected"):
                try:
                    usable = not wire.parse_stream(e.get("resp_text") or "").null
                    why = "LLM generate stream is null!"
                except wire.StreamError as err:
                    usable, why = False, str(err)
            else:
                usable, why = False, f"HTTP {status} {e.get('error') or ''}".strip()
                if wire.retried_by_sdk(status) and self.sdk_tries < 2:
                    self.sdk_tries += 1
                    return False
            self.sdk_tries = 0
            if usable:
                self.llm_tries, self.failed = 0, ""
                return True
            self.llm_tries += 1
            if self.llm_tries < 3:
                return False
            self.llm_tries, self.failed = 0, why
            return True
        self.stream = replays.Stream(self.chats, self.tally, answered=final,
                                     resend_note="DB-GPT (the SDK, or _thinking_native after 10 s) sends it again")


class Replay(Agent):
    def __init__(self, s: Session, h: dict[str, Any], n: int, history: list[tuple[str, str]]) -> None:
        q = s.world.questions[n]
        super().__init__(h, q["text"], q["conv_uid"], history)
        self.s = s
        self.n = n
        self.rebuilt: set[str] = set()

    def context_state(self, n: int, limit: float) -> None:
        e = self.s.world.peek("context")
        if e is None:
            super().context_state(n, limit)
        self.s.world.used.add(e["seq"])
        if e.get("state") != "normal":
            raise tools.Unported(f"the context budget's state is {e.get('state')} ({e.get('tokens')} tokens)")
        self.s.world.taken.append("the context budget's token count (tiktoken)")

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        b = wire.body(request, self.s.cfg)
        e, attempts = self.s.stream.send(b, wire.dumps(b))
        if self.s.failed:
            self.ended = f"_thinking_native raises after three tries ({self.s.failed}): DB-GPT's turn fails"
            raise HostEnd(self.ended)
        self.reply = wire.parse_stream(e["resp_text"])
        return {**wire.to_fausth(self.reply), **({"attempts": attempts} if attempts else {})}

    def run_calls(self, text: str, calls: list[dict[str, Any]], run: Any = None) -> tools.Out:
        return tools.act(text, calls, self.declared, self.s.world, self.memory.conv_uid, self.rebuilt, run)

    def run_tool(self, name: str, args: dict[str, Any]) -> tools.Out:
        return tools.run_tool(name, args, self.declared, self.s.world, self.memory.conv_uid, self.rebuilt)


def embeddings(s: Session, t: compare.Tally) -> tuple[list[tuple[str, str, str]], list[str]]:
    """The datasource summaries' embedding requests: the copy's texts for every database the world summarised,
    matched to the recorded requests by content."""
    out: list[str] = []
    dbs = sorted({e["db"] for e in s.world.entries if e["kind"] == "db" and e.get("call") == "get_columns"})
    mine = []
    for db in dbs:
        for inputs in tools.summary_inputs(s.world, db):
            mine.append(json.dumps({"input": inputs, "model": "openai/text-embedding-3-small"}))
    expected: list[tuple[str, str, str]] = []
    pool = list(mine)
    for e in s.embeds:
        text = e["req_text"]
        if text in pool:
            pool.remove(text)
            expected.append(("POST", "/v1/embeddings", text))
            continue
        match = next((m for m in pool if json.loads(m) == e["body"]), None)
        if match is None:
            t.problem(f"embedding request seq {e['seq']}: no text set of the copy's is this one "
                      f"({json.dumps(e['body'], ensure_ascii=False)[:160]})")
            expected.append(("POST", "/v1/embeddings", ""))
            continue
        pool.remove(match)
        expected.append(("POST", "/v1/embeddings", match))
    if pool:
        t.problem(f"{len(pool)} embedding request(s) of the copy's not in the recording")
    out.append(f"embeddings: {len(s.embeds)} request(s) of the datasource summaries ({', '.join(dbs)}), "
               f"{len(s.embeds) - len(pool) if not pool else len(s.embeds)} matched by content")
    return expected, out


def replay(path: str, opt: argparse.Namespace) -> int:
    world_path = opt.world or str(Path(path).with_suffix("")) + ".world.jsonl"
    if not Path(world_path).exists():
        raise SystemExit(f"no world log at {world_path} (--world)")
    s = Session(path, world_path)
    rep = verdict.Report(f"recording: {path}", f"world log: {world_path}",
                         f"lines: {len(s.lines)}; chat requests: {len(s.chats)}; embedding requests: {len(s.embeds)}")
    t = s.tally
    rep.add(f"model {s.cfg.model}, max_tokens {s.cfg.max_tokens}, temperature {s.cfg.temperature}; database "
            f"{s.db}; {len(s.world.questions)} question(s)")
    logs, complete, history = [], True, []
    rebuilt: set[str] = set()
    for n, q in enumerate(s.world.questions):
        s.world.begin(n)
        rep.add(f"question {n + 1}:")
        host = None
        try:
            h = load(tools.database_context(s.world, s.db))
            host = Replay(s, h, n, history)
            log = run(h, host)
            reason = run_end(log)
            logs.append(log)
        except tools.World as e:
            reason = f"world log: {e}"
        except tools.Unported as e:
            reason = f"not rebuilt: {e}"
        except Exception as e:  # noqa: BLE001
            reason = f"error: {type(e).__name__}: {e}"
        if host is not None:
            rep.add(*host.notes)
            rebuilt |= host.rebuilt
        rep.add(*t.lines)
        t.lines.clear()
        theirs = (s.world.answered(n) or {}).get("final")
        if reason == "harness_end" and host is not None and host.final is not None:
            rep.add(f"  the copy ends where DB-GPT's turn does: {end_text(log)}")
            if theirs is not None and theirs != host.final:
                t.problem(f"  DB-GPT's final answer differs from the copy's terminate output: {theirs[:120]!r}")
                rep.add(t.lines.pop())
            history = history + [(q["text"], theirs if theirs is not None else host.final)]
        elif reason == "harness_end" and host is not None and host.ended:
            rep.add(f"  the copy ends where DB-GPT's turn does: {host.ended}")
            history = history + [(q["text"], theirs or host.ended)]
        elif reason == "host_end" and host is not None and (host.ended or s.stream.ended):
            rep.add(f"  the copy ends where {'DB-GPT' if host.ended else 'the recording'} does: "
                    f"{host.ended or s.stream.ended}")
            if s.stream.ended:
                complete = False
            history = history + [(q["text"], theirs or "")]
        else:
            t.problem(f"  run stopped ({reason})")
            rep.add(t.lines.pop())
            complete = False
            break
    if s.stream.left():
        t.problem(f"not replayed: {s.stream.left()} chat request(s)")
        rep.add(t.lines.pop())
    try:
        emb_expected, emb_lines = embeddings(s, t)
    except (tools.World, tools.Unported) as e:
        emb_expected, emb_lines = [], []
        t.problem(f"embeddings: {e}")
    rep.add(*emb_lines, *t.lines)
    t.lines.clear()
    left = s.world.left()
    if left and complete:
        t.problem(f"world log entries the copy never used: {', '.join(left[:8])}")
        rep.add(t.lines.pop())
    if rebuilt:
        rep.add(f"tools rebuilt by the copy: {', '.join(sorted(rebuilt))}")
    if s.world.taken:
        rep.add("taken from the run, not rebuilt: " + "; ".join(sorted(set(s.world.taken))))
    if s.stream.resent:
        rep.add(f"{s.stream.resent} request(s) sent again after a failed answer")
    # the wire: the recorded order, chat requests from the stream, embeddings as matched
    chats = iter(s.stream.expected)
    embs = iter(emb_expected)
    expected = []
    for e in s.lines:
        p = recording.url_path(e)
        if p.endswith("/chat/completions"):
            expected.append(next(chats, ("-", "-", "")))
        elif p.endswith("/embeddings"):
            expected.append(next(embs, ("-", "-", "")))
        else:
            expected.append(("-", "-", ""))
    rep.add(verdict.token(t.problems, complete, t.same_bytes, t.compared, what="chat requests"))
    wire_ok, out = verdict.wire_sequence(expected, recording.sequence(s.lines), complete, "DB-GPT")
    rep.add(*out)
    more = "".join(lg.text() for lg in logs[1:])
    cli.write_log(getattr(opt, "log", None), logs[0] if logs else None, more)
    return rep.finish(t.problems == 0 and wire_ok, getattr(opt, "report", None))


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    if not opt.no_tools:
        raise SystemExit("live runs only with --no-tools: Mouseion's runners never run model-written SQL here")
    h = load("\n## 数据库信息\n- (no database: live smoke test)\n")
    cfg = wire.WireConfig(model=cli.model_id(opt.model, prefix=""))
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    retry = lives.Retry(tries=3, statuses={lives.NO_ANSWER, 408, 409, 429} | lives.SERVER_ERRORS,
                        wait=lambda n: 0.5 * 2 ** n)

    class Live(Agent):
        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            self.reply = wire.parse_stream(lives.post(url, wire.dumps(wire.body(request, cfg)), headers,
                                                      retry=retry, timeout=600))
            return wire.to_fausth(self.reply)

        def run_calls(self, text: str, calls: list[dict[str, Any]], run: Any = None) -> tools.Out:
            self.ended = "live smoke test: one round"
            return tools.Out(True, "Tools are disabled in this smoke test.", "Tools are disabled in this smoke test.",
                             action=", ".join(c["name"] for c in calls) or None)

    q = cli.task(opt.task)
    return lives.finish(run(h, Live(h, q, "live", [])), opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, replay_options=lambda p: p.add_argument("--world"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
