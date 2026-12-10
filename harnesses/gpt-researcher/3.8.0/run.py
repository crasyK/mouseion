#!/usr/bin/env python3
"""Bare runner for the GPT-Researcher 3.8.0 rebuild (PyPI gpt-researcher 0.17.0, research_report): three harness files
on Fausth's Python engine (harness.yaml the report, its `user_prompt` hooks launching agent.yaml and queries.yaml,
spec §13.1), GPT-Researcher's steps between the requests (gptr.py: the answers' parsing, the custom retriever, the
keyword context), its wire (wire.py) and the world's answers from the run's world log.

    run.py replay <recording.jsonl> --world <mouseion-world.jsonl> [--report FILE] [--log FILE]
    run.py live --task <question> --base-url <url> --model <id> [--key-env NAME] [--log FILE] [--no-tools]

replay checks a recording of the original GPT-Researcher made by Mouseion's proxy (proxy/README.md) with the world
log of the same run (runs/2026-12-10-gpt-researcher-rec1: gptr_run.py's start and end lines, bcp_retriever_server.py's
search exchanges). GPT-Researcher's model requests come one after another (choose_agent, the sub-queries, the report;
its searches run in parallel, the model requests never do), so the recording is walked in order:
  - token-identical: every chat-completions request the copy builds equals GPT-Researcher's, JSON-normalised, and
    the report says which are also the same bytes; the predicted headers (wire.headers) are checked too;
  - wire-identical (by sequence): the copy sends the recorded requests in the recorded order (method, path, body);
  - the world: every search the copy makes is in the world log (by query) and every logged search is used; the
    copy's research context and report equal those of the world log's end line.
Exit 0 when all hold.

live runs a question for real with every search empty (Mouseion never runs a live world from its runners). Never run
in Mouseion's checks.

Ported from GPT-Researcher (Apache License 2.0, Copyright Assaf Elovic).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from fausth.launch import final_text, harness_binding  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402

import gptr  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
REPORT_TYPE = "research_report"


@dataclass
class Stage:
    name: str
    fired: int = 0          # failed or empty answers asked again (create_chat_completion's loop)
    gave_up: bool = False   # every attempt failed
    fallback: bool = False  # the report's second create_chat_completion (the role in the user message)


class Gptr:
    """GPT-Researcher around the engine: the hooks' bindings, the stages, the research; `send` and `search` answer
    from the recording and the world log (replay) or the endpoint (live)."""

    def __init__(self, question: str, model: str, date_utc: str, date_local: str) -> None:
        self.question, self.model_id = question, model
        self.values = {"QUESTION": question, "DATE_UTC": date_utc, "DATE_LOCAL": date_local,
                       "AGENT_ROLE_PROMPT": "", "SEARCH_RESULTS": "", "CONTEXT": ""}
        self.h = load_harness(HARNESS)
        self.asked = False
        self.stack = [Stage("report")]
        self.initial: list[dict[str, Any]] = []
        self.agent: Any = None
        self.role: Any = None
        self.sub_queries: list[str] = []
        self.found: list[tuple[str, list[dict[str, Any]]]] = []   # the `search` calls' queries and results
        self.context = ""
        self.final_report: str | None = None
        self.report_prompt = ""
        self.report_failed = False
        self.notes: list[str] = []

    # -- Fausth host
    def user(self) -> str | None:
        if self.asked:
            return None
        self.asked = True
        return self.question

    def interrupts(self, step: int) -> list[dict[str, str]]:
        return []

    def host_values(self) -> dict[str, str]:
        return dict(self.values)

    @property
    def stage(self) -> Stage:
        return self.stack[-1]

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        st = self.stage.name
        b = wire.body(request, self.model_id, st)
        e, attempts = self.send(b)
        status = int(e.get("status") or 0)
        extra = {"attempts": attempts} if attempts else {}
        if status != 200 or recording.incomplete(e):
            return {"failure": wire.status_error(status, e.get("resp_text") or ""), **extra}
        try:
            late = wire.timed_out(st, e)
        except gptr.NotCovered as ex:
            self.notes.append(f"not covered: {ex}")
            raise InfraFailure(f"not covered: {ex}") from None
        if late:
            return {"failure": late, **extra}
        return {**wire.answer(st, e["resp_text"]), **extra}

    def send(self, b: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        raise NotImplementedError

    def search(self, query: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    # -- bindings
    def call(self, id: str, input: Any) -> dict[str, Any]:
        try:
            if id == "gptr_agent":
                return self.launch("agent", input, self.agent_answer)
            if id == "gptr_search":
                self.initial = self.search(self.question)
                self.values["SEARCH_RESULTS"] = str(self.initial) if self.initial else ""
                return ALLOW
            if id == "gptr_research":
                return self.launch("queries", input, self.research)
            if id == "gptr_report":
                if not self.context.strip():
                    self.final_report = input["with"]["empty"]
                    return decision("deny", text=self.final_report)
                self.report_prompt = input["with"]["text"]
                return decision("replace", text=self.report_prompt)
            if id == "gptr_retry":
                return self.retry(input)
            if id == "gptr_searches":
                return self.searches(input)
            if id == "search":
                found = self.search(input["query"])
                self.found.append((input["query"], found))
                return {"ok": True, "result": json.dumps(found, ensure_ascii=False)}
        except gptr.NotCovered as e:
            self.notes.append(f"not covered: {e}")
            raise InfraFailure(f"not covered: {e}") from None
        return {"ok": False, "error": f"unknown binding {id}"}

    def launch(self, name: str, input: Any, answer: Any) -> dict[str, Any]:
        st = Stage(name)
        self.stack.append(st)
        try:
            bind = harness_binding(self, lambda i: i["with"]["task"], harness=lambda i: i["with"]["harness"],
                                   values=self.host_values(), answer=lambda log: answer(log, st))
            return bind(input)
        finally:
            self.stack.pop()

    def agent_answer(self, log: Any, st: Stage) -> dict[str, Any]:
        self.agent, self.role = gptr.choose_agent(None if st.gave_up else final_text(log))
        role = f"{self.role}"
        if not role:
            raise gptr.NotCovered("an empty agent role prompt (GPT-Researcher sends an empty system message)")
        self.values["AGENT_ROLE_PROMPT"] = role
        return ALLOW

    def research(self, log: Any, st: Stage) -> dict[str, Any]:
        if st.gave_up:
            raise gptr.NotCovered("every sub-query attempt failed: GPT-Researcher's fallbacks (max_tokens 8000, then "
                                  "SMART_LLM)")
        self.context = gptr.research_context(self.question, self.initial, self.found)
        self.values["CONTEXT"] = self.context
        return ALLOW

    def searches(self, input: dict[str, Any]) -> dict[str, Any]:
        """The queries run's answer: its sub-queries and the query itself, searched as calls of the reply."""
        reply = input.get("reply") or {}
        if "failure" in reply or not reply.get("text"):
            return ALLOW   # the retry hook ended the run (every attempt failed)
        self.sub_queries = gptr.sub_queries(reply["text"], self.question)
        queries = [*self.sub_queries, self.question]   # not a subtopic report: the query itself too
        return decision("allow", call=[{"tool": "search", "input": {"query": q}} for q in queries])

    def retry(self, input: dict[str, Any]) -> dict[str, Any]:
        st, reply = self.stage, input.get("reply") or {}
        failed = "failure" in reply or not reply.get("text")
        if not failed:
            return ALLOW
        st.fired += 1
        why = reply.get("failure") or "an empty answer"
        if st.fired < input["with"]["attempts"]:
            self.notes.append(f"  {st.name}: {why} (attempt {st.fired}): create_chat_completion asks again")
            return decision("retry")
        if st.name == "report" and not st.fallback:
            # generate_report's except: the same request once more as one user message, the role prompt first,
            # with create_chat_completion's ten attempts of its own
            st.fallback, st.fired = True, 0
            self.notes.append(f"  report: {why} (attempt {input['with']['attempts']}): generate_report's fallback, "
                              "the role prompt in the user message")
            return decision("retry", replace_context={
                "system": "", "messages": [{"role": "user", "text": f"{self.role}\n\n{self.report_prompt}"}]})
        st.gave_up = True
        if st.name == "report":
            self.report_failed = True   # generate_report raises: write_report ends with GPT-Researcher's error
            return decision("end", text="report: every attempt of the fallback failed")
        return decision("end", text=f"{st.name}: every attempt failed")


# ---------------------------------------------------------------- the world log

class World:
    def __init__(self, path: str) -> None:
        self.lines = [json.loads(x) for x in Path(path).read_text("utf-8").splitlines() if x.strip()]
        starts = [x for x in self.lines if x.get("kind") == "start"]
        ends = [x for x in self.lines if x.get("kind") == "end"]
        if len(starts) != 1:
            raise SystemExit(f"the world log has {len(starts)} start lines")
        self.start, self.end = starts[0], (ends[0] if ends else None)
        self.searches = [x for x in self.lines if x.get("kind") == "search"]
        self.used = [False] * len(self.searches)

    def take(self, query: str) -> dict[str, Any] | None:
        for i, s in enumerate(self.searches):
            if not self.used[i] and s.get("method") == "GET" and gptr.search_query(s["path"]) == query:
                self.used[i] = True
                return s
        return None

    def unused(self) -> list[dict[str, Any]]:
        return [s for i, s in enumerate(self.searches) if not self.used[i]]


def settings_problems(start: dict[str, Any]) -> list[str]:
    out = []
    s = start.get("settings") or {}
    if start.get("report_type") != REPORT_TYPE:
        out.append(f"report_type {start.get('report_type')!r}: the files are made for {REPORT_TYPE!r}")
    if s.get("RETRIEVER") != "custom":
        out.append(f"RETRIEVER {s.get('RETRIEVER')!r}: the files are made for the custom retriever alone")
    for k in ("FAST_LLM", "SMART_LLM", "STRATEGIC_LLM"):
        if not str(s.get(k) or "").startswith("openai:"):
            out.append(f"{k} {s.get(k)!r}: the copy speaks the openai provider only")
    if len({s.get("SMART_LLM"), s.get("STRATEGIC_LLM")}) != 1:
        out.append("SMART_LLM and STRATEGIC_LLM differ (one model per run in the copy)")
    for k in gptr.ENV:
        if s.get(k) not in (None, "", "auto") and not (k == "CONTEXT_FILTER" and s.get(k) == "keyword"):
            out.append(f"{k} is set ({s.get(k)!r}): the copy runs GPT-Researcher's defaults")
    return out


# ---------------------------------------------------------------- replay

class Replay(Gptr):
    def __init__(self, path: str, opt: argparse.Namespace) -> None:
        self.world = World(opt.world)
        st = self.world.start
        model = str((st.get("settings") or {}).get("SMART_LLM") or "").split(":", 1)[-1]
        super().__init__(st["question"], model, st["date_utc"], st["date_local"])
        self.lines = recording.read_lines(path)
        # The proxy writes a line when its answer ends: the sending order is `seq` (an answer GPT-Researcher gave up
        # on ends after the requests that followed it).
        self.chats = sorted(recording.requests(self.lines, suffix="/chat/completions"), key=lambda e: e["seq"])
        for e, nxt in zip(self.chats, self.chats[1:] + [None]):
            # (non-streamed only: a stream's latency at the proxy runs a few seconds past its last chunk)
            if (nxt is not None and not e["body"].get("stream") and e.get("ts") is not None
                    and e.get("latency_s") is not None):
                e["abandoned"] = float(nxt["ts"]) < float(e["ts"]) + float(e["latency_s"])
        self.report = verdict.Report(f"recording: {path}", f"world log: {opt.world}",
                                     f"lines: {len(self.lines)}; chat requests: {len(self.chats)}; searches: "
                                     f"{len(self.world.searches)}")
        self.tally = compare.Tally("gptr", lines=self.report.lines)
        sdk = {"n": 0}

        def answered(e: dict[str, Any]) -> bool:
            """A whole answer for GPT-Researcher's loop: a 200, or a failure the SDK no longer re-sends (max_retries
            2: three requests on no answer, 408, 409, 429 and 5xx), which create_chat_completion then counts."""
            status = 0 if recording.incomplete(e) else int(e.get("status") or 0)
            if status == 200:
                sdk["n"] = 0
                return True
            if wire.sdk_retried(status):
                sdk["n"] += 1
                if sdk["n"] < 3:
                    return False
            sdk["n"] = 0
            return True
        self.stream = replays.Stream(self.chats, self.tally, path="/v1/chat/completions",
                                     resend_note="the OpenAI SDK sends the same request again",
                                     label=lambda n, e: f"{self.stage.name} request {n} (seq {e['seq']})",
                                     answered=answered)
        self.ended = ""
        self.searched: list[str] = []

    def send(self, b: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        try:
            return self.stream.send(b, wire.dumps(b))
        except HostEnd as ex:
            self.ended = self.ended or str(ex)
            raise

    def search(self, query: str) -> list[dict[str, Any]]:
        self.searched.append(query)
        s = self.world.take(query)
        if s is None:
            raise InfraFailure(f"the world log has no (further) search for {query!r}")
        return gptr.retriever_results(int(s.get("status") or 0), s.get("resp_text") or "")

    def check_headers(self) -> None:
        """Each answered request's predicted headers; the SDK's retry count runs over its re-sends."""
        n, stage_of = 0, {}
        for e in self.chats:
            try:
                b = json.loads(e["req_text"])
            except ValueError:
                continue
            msgs = b.get("messages") or []
            stage = "report" if b.get("stream") else ("agent" if msgs and msgs[0].get("role") == "system"
                                                       else "queries")
            stage_of[e["seq"]] = stage
            want = wire.headers(stage, n)
            got = {k.lower(): v for k, v in (e.get("req_headers") or {}).items()}
            diff = {k: (v, got.get(k)) for k, v in want.items() if got.get(k) != v}
            if diff:
                self.tally.problem(f"seq {e['seq']}: headers differ (copy, recorded): {diff}")
            status = 0 if recording.incomplete(e) else int(e.get("status") or 0)
            n = n + 1 if status != 200 and wire.sdk_retried(status) and n < 2 else 0


def replay(path: str, opt: argparse.Namespace) -> int:
    if not opt.world:
        raise SystemExit("replay needs --world <mouseion-world.jsonl> (the run's world log)")
    r = Replay(path, opt)
    rep, t, w = r.report, r.tally, r.world
    for p in settings_problems(w.start):
        t.problem(f"not covered: {p}")
    rep.add(f"model {r.model_id}; dates {w.start['date_utc']!r} / {w.start['date_local']!r}; "
            f"versions {json.dumps(w.start.get('versions') or {}, sort_keys=True)}")
    if w.end and (w.end.get("date_utc"), w.end.get("date_local")) != (w.start["date_utc"], w.start["date_local"]):
        t.problem("the date changed during the run (GPT-Researcher reads it at each prompt): not covered")
    log = None
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    rep.add(*r.notes)
    rep.add(f"agent {r.agent!r}; sub-queries {len(r.sub_queries)}; searches {len(r.searched)}; context "
            f"{len(r.context)} chars")
    world_end = (w.end or {}).get("error")
    complete = False
    if reason in ("stop", "harness_end") or (reason == "stop" and r.final_report):
        complete = True
        report = r.final_report if r.final_report is not None else final_text(log)
        rep.add("the copy ends where GPT-Researcher's run does" + (f": {end_text(log)}" if reason == "harness_end"
                                                                  else ""))
        if w.end is None:
            t.problem("the world log has no end line: GPT-Researcher's run didn't finish")
        elif r.report_failed:
            if "Failed to get response from openai API" not in str(world_end or ""):
                t.problem(f"the copy's report failed, GPT-Researcher's run ended with {world_end!r}")
        elif world_end:
            t.problem(f"GPT-Researcher's run ended with an error the copy doesn't predict: {world_end}")
        else:
            if w.end.get("context") not in (r.context, [] if not r.context else r.context):
                t.problem("the research context differs from GPT-Researcher's")
            if w.end.get("report") != report:
                t.problem("the report differs from GPT-Researcher's")
            if w.end.get("role") != r.role:
                t.problem(f"the agent role differs: {r.role!r} vs {w.end.get('role')!r}")
    elif reason in ("host_end", "infra_failure"):
        rep.add(f"the copy ends where the recording does: {r.ended or reason}")
        if w.end is not None and not world_end:
            t.problem("GPT-Researcher's run finished (the world log's end line), so the recording is whole: the copy "
                      "stops early")
    else:
        t.problem(f"run stopped ({reason})")
    r.check_headers()
    unsent = r.stream.left()
    if unsent and complete:
        t.problem(f"not replayed: {unsent} chat request(s) of the recording")
    if w.unused() and complete:
        t.problem(f"not replayed: {len(w.unused())} search(es) of the world log: "
                  f"{[gptr.search_query(s['path']) for s in w.unused()][:5]}")
    rep.add(verdict.token(t.problems, complete, t.same_bytes, t.compared, what="chat requests"))
    wire_ok, wire_lines = verdict.wire_sequence(r.stream.expected, recording.sequence(r.chats), complete,
                                                "GPT-Researcher")
    rep.add(*wire_lines)
    cli.write_log(getattr(opt, "log", None), log)
    return rep.finish(t.problems == 0 and wire_ok and not (unsent and complete), getattr(opt, "report", None))


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    from datetime import date, datetime, timezone
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    retry = lives.Retry(tries=3, statuses={lives.NO_ANSWER, 408, 409, 429} | lives.SERVER_ERRORS,
                        wait=lambda n: 0.5 * 2 ** n)

    class Live(Gptr):
        def send(self, b: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
            text = lives.post(url, wire.dumps(b), headers, retry=retry, timeout=600)
            return {"status": 200, "resp_text": text}, []

        def search(self, query: str) -> list[dict[str, Any]]:
            return []   # Mouseion's runner has no search world

    host = Live(opt.task, cli.model_id(opt.model), datetime.now(timezone.utc).strftime("%B %d, %Y"),
                str(date.today()))
    return lives.finish(run(host.h, host), opt.log)


def replay_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--world")


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, replay_options=replay_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
