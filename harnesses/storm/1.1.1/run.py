"""STORM 1.1.1's bare runner: the Fausth engine (harness.yaml, one run per dspy predictor call) plus STORM's pipeline
around it (storm_text.py, dsp_template.py).

    run.py replay <recording.jsonl> --world <mouseion-world.jsonl> [--report F] [--log F]
    run.py live --task "<topic>" --base-url URL --model M   (never run: needs the corpus and the encoders)

replay walks one trial of the recording run (runs/2026-12-10-storm-rec1/): one article, STORMWikiRunner.run with
research, outline, article and polish. The world log holds what isn't a model request: the settings, every VectorRM
search (the embedding model and the vector store answer), the query order TopicExpert passes (`list(set(...))`,
Python's string hash), each Wikipedia fetch the persona step tries, the conversations' order (threads) and each URL's
snippet order (string hash), each section retrieval (the MiniLM encoder and argsort) and the order the sections came
back (threads). The copy runs the pipeline one call at a time: each conversation in turn, each section in turn.

STORM runs its conversations and sections in threads, so the recorded requests come in no order the copy can rebuild:
each request the copy builds is matched by content against the recorded ones not yet matched (gap 6). It is
token-identical when every request the copy builds is a recorded one, JSON and bytes, and every recorded request is
matched; wire-identical when, besides, each resend is one the OpenAI SDK makes (`x-stainless-retry-count`), each
thread's requests went out in the copy's order, and each stage's after the previous stage's. A request the copy builds
a second time, after the first was answered, is STORM's cache's (LiteLLM's disk cache and an lru_cache): not sent,
unless the recording holds it again (two threads missed the cache at once).

Ported from STORM (knowledge-storm 1.1.1, MIT License, Copyright (c) 2024 Stanford Open Virtual Assistant Lab).
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import run  # noqa: E402
from mouseion_lib import cli, compare, recording, verdict  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, hook_with, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402

import dsp_template  # noqa: E402
import storm_text as st  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
DEFAULT_PERSONA = "Basic fact writer: Basic fact writer focusing on broadly covering the basic facts about the topic."
SORRY_ANSWER = "Sorry, I cannot answer this question. Please ask another question."
SORRY_FIND = "Sorry, I cannot find information for this question. Please ask another question."
RUNNER_DEFAULTS = {"max_conv_turn": 3, "max_perspective": 3, "max_search_queries_per_turn": 3, "search_top_k": 3,
                   "retrieve_top_k": 3, "max_thread_num": 10}
STAGES = ("persona", "conversations", "outline", "sections", "polish")


class NotCovered(Exception):
    """A path of STORM the copy doesn't rebuild (a Wikipedia page that answered)."""


class CallFailed(Exception):
    """A predictor call raised in STORM (an HTTP failure after the SDK's resends, a null reply, dspy's assert)."""


# ---------------------------------------------------------------- the recorded requests

class Pool:
    """The recorded chat requests, matched by content (STORM's threads send in no order the copy rebuilds)."""

    def __init__(self, chats: list[dict[str, Any]], tally: compare.Tally, notes: list[str]) -> None:
        self.items = sorted(chats, key=lambda e: int(e.get("seq") or 0))
        self.used: set[int] = set()
        self.tally, self.notes = tally, notes
        self.cache: dict[str, dict[str, Any]] = {}   # body text → the answer STORM's caches keep
        self.n = 0
        self.wire_problems: list[str] = []
        self.seqs: dict[str, list[int]] = {}         # thread → the seqs of its requests, in the copy's order
        self.stage_seqs: dict[str, list[int]] = {}
        self.cache_hits = 0

    def _find(self, b: dict[str, Any]) -> int | None:
        for i, e in enumerate(self.items):
            if i not in self.used and e["body"] == b:
                return i
        return None

    def _nearest(self, text: str) -> int | None:
        best, score = None, -1
        for i, e in enumerate(self.items):
            if i in self.used:
                continue
            t = e.get("req_text") or ""
            k = 0
            for a, c in zip(t, text):
                if a != c:
                    break
                k += 1
            if k > score:
                best, score = i, k
        return best

    def send(self, b: dict[str, Any], label: str, thread: str, stage: str) -> dict[str, Any] | None:
        """One request as STORM's LitellmModel makes it: the cache, else the SDK's sends. Returns the answer entry
        (None when the recording has no more requests), with `_failed` when the call raised."""
        text = wire.dumps(b)
        attempt = 0
        attempts: list[str] = []
        while True:
            i = self._find(b)
            if i is None and attempt == 0 and text in self.cache:
                self.cache_hits += 1
                self.tally.lines.append(f"{label}: served from STORM's cache (the same request was answered before)")
                return {**self.cache[text], "_cached": True}
            exact = i is not None
            if i is None:
                i = self._nearest(text)
                if i is None:
                    self.tally.problem(f"{label}: the copy sends a request the recording doesn't hold (none left)")
                    return None
            e = self.items[i]
            self.used.add(i)
            self.n += 1
            seq = int(e.get("seq") or 0)
            ok = self.tally.compare(f"{label} (seq {seq})", b, text, e["body"], e["req_text"])
            hdr = headers(e)
            rc = hdr.get("x-stainless-retry-count")
            if rc is not None and str(rc) != str(attempt):
                self.wire_problems.append(f"{label} (seq {seq}): x-stainless-retry-count {rc}, the SDK's would be "
                                          f"{attempt}")
            self.seqs.setdefault(thread, []).append(seq)
            self.stage_seqs.setdefault(stage, []).append(seq)
            kind, why = wire.outcome(e)
            if kind == "ok":
                self.cache[text] = e
                return {**e, "_attempts": attempts} if attempts else e
            if kind == "resend" and attempt < wire.MAX_RETRIES:
                attempt += 1
                attempts.append(f"seq {seq}: {why}")
                self.notes.append(f"  seq {seq}: {why}: the OpenAI SDK sends the same request again (retry {attempt})")
                continue
            self.notes.append(f"  seq {seq}: {why}: the call raises ({'resends used up' if kind == 'resend' else 'no resend'})")
            return {**e, "_failed": why}

    def left(self) -> list[dict[str, Any]]:
        return [e for i, e in enumerate(self.items) if i not in self.used]

    def order_problems(self) -> list[str]:
        out = []
        for th, seqs in self.seqs.items():
            if seqs != sorted(seqs):
                out.append(f"thread {th}: its requests went out as seq {seqs}, not in the copy's order")
        prev_max, prev = 0, None
        for st_ in STAGES:
            s = self.stage_seqs.get(st_)
            if not s:
                continue
            if min(s) < prev_max:
                out.append(f"stage {st_}: seq {min(s)} went out before stage {prev}'s last (seq {prev_max})")
            prev_max, prev = max(prev_max, max(s)), st_
        return out


def headers(e: dict[str, Any]) -> dict[str, str]:
    h = e.get("req_headers") or {}
    if isinstance(h, str):
        try:
            h = ast.literal_eval(h)
        except (ValueError, SyntaxError):
            return {}
    return {str(k).lower(): v for k, v in (h.items() if isinstance(h, dict) else h)}


# ---------------------------------------------------------------- the world log

class World:
    def __init__(self, path: str) -> None:
        self.entries = [json.loads(x) for x in Path(path).read_text("utf-8").splitlines() if x.strip()]
        self.start = next(e for e in self.entries if e["kind"] == "start")
        self.end = next((e for e in self.entries if e["kind"] == "end"), None)
        self.fetches = [e for e in self.entries if e["kind"] == "fetch"]
        self.retrieves = [e for e in self.entries if e["kind"] == "retrieve"]
        self.searches: dict[str, list[dict[str, Any]]] = {}
        for e in self.entries:
            if e["kind"] == "search":
                self.searches.setdefault(e["query"], []).append(e)
        self.conversations = next((e for e in self.entries if e["kind"] == "conversations"), None)
        self.ranks = [e for e in self.entries if e["kind"] == "rank"]
        self.sections = [e for e in self.entries if e["kind"] == "section"]
        self.used_retrieves: set[int] = set()
        self.used_ranks: set[int] = set()
        self.fetch_i = 0

    def fetch(self, url: str) -> dict[str, Any]:
        if self.fetch_i >= len(self.fetches):
            raise st.OrderMismatch(f"the copy fetches {url!r}; the world log holds no more fetches")
        e = self.fetches[self.fetch_i]
        self.fetch_i += 1
        if e["url"] != url:
            raise st.OrderMismatch(f"the copy fetches {url!r}; the world log's next fetch is {e['url']!r}")
        return e

    def retrieve_order(self, queries: list[str]) -> list[str]:
        """TopicExpert's `list(set(queries))`: the order the world log shows for this set."""
        want = set(queries)
        for i, e in enumerate(self.retrieves):
            if i not in self.used_retrieves and set(e["queries"]) == want and len(e["queries"]) == len(want):
                self.used_retrieves.add(i)
                return list(e["queries"])
        raise st.OrderMismatch(f"no retrieval of the queries {sorted(want)!r} in the world log")

    def search(self, query: str, k: int) -> list[dict[str, Any]]:
        es = self.searches.get(query)
        if not es:
            raise st.OrderMismatch(f"no search for {query!r} in the world log")
        first = es[0]["results"]
        for e in es[1:]:
            # the scores (unused by STORM) may differ in their last bits between threads (bge-m3 on the CPU)
            if [(r["content"], r["metadata"]) for r in e["results"]] != [(r["content"], r["metadata"]) for r in first]:
                raise st.OrderMismatch(f"the searches for {query!r} answered differently")
        if es[0]["k"] != k:
            raise st.OrderMismatch(f"the search for {query!r} asked k {es[0]['k']}, the copy {k}")
        return first

    def rank(self, queries: list[str], k: int, n_snippets: int) -> dict[str, Any]:
        for i, e in enumerate(self.ranks):
            if i not in self.used_ranks and e["queries"] == queries:
                self.used_ranks.add(i)
                if e["k"] != k or e["n_snippets"] != n_snippets:
                    raise st.OrderMismatch(f"the section retrieval for {queries!r}: k {e['k']} over {e['n_snippets']} "
                                           f"snippets in the world log, the copy's k {k} over {n_snippets}")
                return e
        raise st.OrderMismatch(f"no section retrieval of {queries!r} in the world log")


# ---------------------------------------------------------------- one predictor call: one engine run

class Call(Host):
    """One dspy predictor call around the engine: `predict` renders, `parse` extracts and extends."""

    def __init__(self, name: str, inputs: dict[str, Any], spec: dict[str, Any], cfg: wire.WireConfig,
                 send: Any) -> None:
        super().__init__(name, {"PREDICTOR": name})
        self.name, self.spec, self.cfg, self._send = name, spec, cfg, send
        self.tmpl = dsp_template.Template(spec)
        self.example: dict[str, Any] = dict(inputs)
        self.depth = 2                    # _generate's max_depth
        self.mt = cfg.max_tokens
        self.content: str | None = None
        self.result: dict[str, Any] | None = None
        self.failure: str | None = None
        self.requests = 0

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "storm_predict":
            spec = input["with"][self.name]
            if spec != self.spec:
                return {"ok": False, "error": "the hook's signature data isn't the copy's"}
            prompt = self.tmpl(self.example, show_guidelines=spec["guidelines"])
            return decision("replace_context", messages=[{"role": "user", "text": prompt}])
        if id == "storm_parse":
            if self.content is None:
                self.failure = "AttributeError: 'NoneType' object has no attribute 'strip' (the reply's content is null)"
                return decision("end", text=self.failure)
            completion = self.tmpl.extract(self.example, self.content)
            idx = self.tmpl.missing(completion)
            if idx is None:
                self.result = completion
                return ALLOW
            if self.depth <= 0:
                self.failure = "AssertionError (dspy's _generate: max_depth reached with a field still missing)"
                return decision("end", text=self.failure)
            completion[self.tmpl.fields[idx].key] = ""
            self.example = completion
            self.depth -= 1
            self.mt = dsp_template.extension_max_tokens(self.mt)
            return decision("retry", request={"max_tokens": self.mt, "n": 1, "temperature": 0.0})
        return {"ok": False, "error": f"unknown binding {id}"}

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        b = wire.body(request, self.cfg)
        self.requests += 1
        e = self._send(b, self.requests)
        if e is None:
            self.failure = "the recording ends"
            return {"text": "", "failure": "the recording ends"}
        if "_failed" in e:
            self.failure = f"the request failed ({e['_failed']})"
            return {"text": "", "failure": self.failure}
        self.content = wire.content(e)
        out: dict[str, Any] = {"text": self.content or "", "reasoning": wire.reasoning(e)}
        if e.get("_cached"):
            out["cached"] = True               # served from STORM's cache, not sent (Fausth 0.7.6)
        if e.get("_attempts"):
            out["attempts"] = e["_attempts"]   # the SDK's resends (Fausth 0.7.3 `attempt` entries)
        return out


# ---------------------------------------------------------------- the pipeline

class Storm:
    def __init__(self, h: dict[str, Any], world: World, pool: Pool, rep: verdict.Report) -> None:
        self.h, self.world, self.pool, self.rep = h, world, pool, rep
        self.specs = hook_with(h, "predict")
        s = world.start["settings"]
        self.topic: str = world.start["topic"]
        self.model = s["model"].removeprefix("openai/")
        self.max_tokens: dict[str, int] = s["max_tokens"]
        req = h.get("request") or {}
        if (s["temperature"], s["top_p"]) != (req.get("temperature"), req.get("top_p")):
            raise SystemExit(f"the recording's sampling (temperature {s['temperature']}, top_p {s['top_p']}) isn't "
                             f"harness.yaml's request ({req.get('temperature')}, {req.get('top_p')})")
        self.args = {**RUNNER_DEFAULTS, **s["runner_args"]}
        self.remove_duplicate = s.get("remove_duplicate", False)
        self.logs: list[Any] = []
        self.calls = 0
        self.stage = "persona"

    def predict(self, name: str, inputs: dict[str, Any], thread: str) -> dict[str, Any]:
        spec = self.specs[name]
        cfg = wire.WireConfig(model=self.model, max_tokens=self.max_tokens[spec["lm"]])
        self.calls += 1
        n = self.calls
        stage = self.stage

        def send(b: dict[str, Any], k: int) -> dict[str, Any] | None:
            label = f"call {n} {name} [{thread}]" + (f" extension {k - 1}" if k > 1 else "")
            return self.pool.send(b, label, thread, stage)
        host = Call(name, inputs, spec, cfg, send)
        log = run(self.h, host)
        self.logs.append(log)
        if host.failure:
            raise CallFailed(f"{name}: {host.failure}")
        if host.result is None:
            raise CallFailed(f"{name}: the run ended without a reply ({run_end(log)})")
        return host.result

    # -- persona_generator.CreateWriterWithPersona
    def personas(self) -> list[str]:
        self.stage = "persona"
        related = self.predict("related_topics", {"topic": self.topic}, "main")["related_topics"]
        urls = [s[s.find("http"):] for s in related.split("\n") if "http" in s]
        examples = []
        for url in urls:
            e = self.world.fetch(url)
            if "error" in e:
                self.rep.add(f"  fetch {url}: {e['error']['type']} (STORM logs it and skips the page)")
                continue
            raise NotCovered(f"the Wikipedia page {url} answered (HTTP {e.get('status')}): its title and table of "
                             "contents (BeautifulSoup) aren't rebuilt")
        if not examples:
            examples.append("N/A")
        out = self.predict("gen_persona", {"topic": self.topic, "examples": "\n----------\n".join(examples)},
                           "main")["personas"]
        personas = []
        for s in out.split("\n"):
            m = re.search(r"\d+\.\s*(.*)", s)
            if m:
                personas.append(m.group(1))
        return [DEFAULT_PERSONA] + personas[:self.args["max_perspective"]]

    # -- knowledge_curation.TopicExpert
    def expert(self, question: str, thread: str) -> tuple[str, list[str], list[st.Information]]:
        qs = self.predict("generate_queries", {"topic": self.topic, "question": question}, thread)["queries"]
        queries = [q.replace("-", "").strip().strip('"').strip('"').strip() for q in qs.split("\n")]
        queries = queries[:self.args["max_search_queries_per_turn"]]
        results: list[st.Information] = []
        for q in self.world.retrieve_order(queries):
            for r in self.world.search(q, self.args["search_top_k"]):
                md = r["metadata"]
                info = st.Information.from_dict({"description": md["description"],
                                                 "snippets": [st.remove_citations(r["content"])],
                                                 "title": md["title"], "url": md["url"]})
                info.meta["query"] = q
                results.append(info)
        if results:
            info_text = ""
            for n, r in enumerate(results):
                info_text += "\n".join(f"[{n + 1}]: {s}" for s in r.snippets[:1])
                info_text += "\n\n"
            info_text = st.limit_word_count_preserve_newline(info_text, 1000)
            try:
                answer = self.predict("answer_question", {"topic": self.topic, "conv": question, "info": info_text},
                                      thread)["answer"]
                answer = st.remove_uncompleted_sentences_with_citations(answer)
            except CallFailed as ex:
                self.rep.add(f"  [{thread}] answer_question raised ({ex}): STORM's expert says sorry")
                answer = SORRY_ANSWER
        else:
            answer = SORRY_FIND
        return answer, queries, results

    # -- knowledge_curation.ConvSimulator
    def conversation(self, persona: str, thread: str) -> list[st.DialogueTurn]:
        dlg: list[st.DialogueTurn] = []
        for _ in range(self.args["max_conv_turn"]):
            conv = []
            for turn in dlg[:-4]:
                conv.append(f"You: {turn.user_utterance}\nExpert: Omit the answer here due to space limit.")
            for turn in dlg[-4:]:
                conv.append(f"You: {turn.user_utterance}\nExpert: {st.remove_citations(turn.agent_utterance)}")
            conv_text = "\n".join(conv).strip() or "N/A"
            conv_text = st.limit_word_count_preserve_newline(conv_text, 2500)
            name = "ask_question_with_persona" if persona is not None and len(persona.strip()) > 0 else "ask_question"
            question = self.predict(name, {"topic": self.topic, "persona": persona, "conv": conv_text},
                                    thread)["question"]
            if question == "":
                break
            if question.startswith("Thank you so much for your help!"):
                break
            answer, queries, results = self.expert(question, thread)
            dlg.append(st.DialogueTurn(agent_utterance=answer, user_utterance=question, search_queries=queries,
                                       search_results=results))
        return dlg

    def research(self) -> st.StormInformationTable:
        personas = self.personas()
        self.stage = "conversations"
        dlgs: list[tuple[str, list[st.DialogueTurn] | None]] = []
        failed = None
        for i, p in enumerate(personas):
            try:
                dlgs.append((p, self.conversation(p, f"conversation {i + 1}")))
            except CallFailed as ex:
                failed = failed or ex
                dlgs.append((p, None))
                self.rep.add(f"  conversation {i + 1} raises ({ex}); the others run to their end")
        if failed:
            raise failed
        logged = self.world.conversations
        if logged is None:
            raise st.OrderMismatch("the world log has no `conversations` entry")
        order = logged["order"]
        if sorted(order) != sorted(p for p, _ in dlgs):
            raise st.OrderMismatch("the world log's conversations aren't the copy's personas")
        left = list(dlgs)
        conversations = []
        for p in order:
            j = next(j for j, (q, _) in enumerate(left) if q == p)
            _, d = left.pop(j)
            conversations.append((p, st.clean_up_citation(d)))
        if len(set(order)) != len(order):
            self.rep.add("  two personas have the same text: their conversations are paired in submission order")
        return st.StormInformationTable(conversations, {u: s for u, s in logged["url_snippets"]})

    # -- outline_generation.WriteOutline
    def outline(self, table: st.StormInformationTable) -> st.StormArticle:
        self.stage = "outline"
        turns = sum([conv for (_, conv) in table.conversations], [])
        trimmed = [t for t in turns
                   if not ("topic you" in t.agent_utterance.lower() or "topic you" in t.user_utterance.lower())]
        conv = "\n".join(f"Wikipedia Writer: {t.user_utterance}\nExpert: {t.agent_utterance}" for t in trimmed)
        conv = st.remove_citations(conv)
        conv = st.limit_word_count_preserve_newline(conv, 5000)
        old = st.clean_up_outline(self.predict("draft_page_outline", {"topic": self.topic}, "main")["outline"])
        new = st.clean_up_outline(self.predict("write_page_outline",
                                               {"topic": self.topic, "old_outline": old, "conv": conv},
                                               "main")["outline"])
        return st.StormArticle.from_outline_str(topic=self.topic, outline_str=new)

    # -- article_generation.StormArticleGenerationModule
    def section(self, table: st.StormInformationTable, name: str, queries: list[str],
                thread: str) -> dict[str, Any]:
        k = self.args["retrieve_top_k"]
        r = self.world.rank(queries, k, len(table.collected_snippets))
        collected = table.retrieve_information(r["top"], r["out"])
        info = ""
        for idx, si in enumerate(collected):
            info += f"[{idx + 1}]\n" + "\n".join(si.snippets)
            info += "\n\n"
        info = st.limit_word_count_preserve_newline(info, 1500)
        out = self.predict("write_section", {"topic": self.topic, "info": info, "section": name}, thread)["output"]
        return {"section_name": name, "section_content": st.clean_up_section(out), "collected_info": collected}

    def article(self, table: st.StormInformationTable, outline: st.StormArticle) -> st.StormArticle:
        self.stage = "sections"
        table.prepare_table_for_retrieval()
        names = outline.get_first_level_section_names()
        outs: list[dict[str, Any]] = []
        if not names:
            self.rep.add("  the outline has no section: STORM writes one section searched with the topic")
            outs = [self.section(table, self.topic, [self.topic], "section 1")]
        else:
            failed = None
            n = 0
            for title in names:
                if title.lower().strip() == "introduction":
                    continue
                if title.lower().strip().startswith("conclusion") or title.lower().strip().startswith("summary"):
                    continue
                n += 1
                queries = outline.get_outline_as_list(root_section_name=title, add_hashtags=False)
                try:
                    outs.append(self.section(table, title, queries, f"section {n}"))
                except CallFailed as ex:
                    failed = failed or ex
                    self.rep.add(f"  section {n} raises ({ex}); the others run to their end")
            if failed:
                raise failed
            # the as_completed order the world log shows (update_section's argument, by its hash)
            shas = [e["sha256"] for e in self.world.sections]
            mine = [hashlib.sha256(o["section_content"].encode()).hexdigest() for o in outs]
            if sorted(shas) != sorted(mine):
                raise st.OrderMismatch("the world log's sections aren't the copy's")
            left = list(outs)
            ordered = []
            for s in shas:
                j = next(j for j, o in enumerate(left)
                         if hashlib.sha256(o["section_content"].encode()).hexdigest() == s)
                ordered.append(left.pop(j))
            outs = ordered
        art = copy.deepcopy(outline)
        for o in outs:
            art.update_section(parent_section_name=self.topic, current_section_content=o["section_content"],
                               current_section_info_list=o["collected_info"])
        art.post_processing()
        return art

    # -- article_polish.PolishPageModule
    def polish(self, draft: st.StormArticle) -> None:
        self.stage = "polish"
        text = draft.to_string()
        lead = self.predict("write_lead", {"topic": self.topic, "draft_page": text}, "main")["lead_section"]
        if "The lead section:" in lead:
            lead = lead.split("The lead section:")[1].strip()
        if self.remove_duplicate:
            self.predict("polish_page", {"draft_page": text}, "main")

    def run(self) -> None:
        table = self.research()
        outline = self.outline(table)
        draft = self.article(table, outline)
        self.polish(draft)


# ---------------------------------------------------------------- replay

class Logs:
    def __init__(self, logs: list[Any]) -> None:
        self.logs = logs

    def text(self) -> str:
        return "".join(log.text() for log in self.logs)


def replay(path: str, opt: argparse.Namespace) -> int:
    if not opt.world:
        raise SystemExit("replay needs --world <mouseion-world.jsonl> (the launcher's log of the same trial)")
    h = load_harness(HARNESS)
    lines = sorted(recording.read_lines(path), key=lambda e: int(e.get("seq") or 0))
    chats = recording.requests(lines, suffix="/chat/completions")
    world = World(opt.world)
    rep = verdict.Report(f"recording: {path}", f"world log: {opt.world}",
                         f"lines: {len(lines)}; chat requests: {len(chats)}; topic: {world.start['topic']!r}; "
                         f"PYTHONHASHSEED {world.start.get('pythonhashseed')}")
    tally = compare.Tally("storm", lines=rep.lines)
    notes: list[str] = []
    pool = Pool(chats, tally, notes)
    storm = Storm(h, world, pool, rep)
    complete = True
    error = None
    try:
        storm.run()
    except CallFailed as ex:
        error = str(ex)
    except (NotCovered, st.OrderMismatch) as ex:
        tally.problem(f"not covered: {type(ex).__name__}: {ex}")
        complete = False
    rep.add(*notes)
    end = world.end
    if end is None:
        rep.add("the world log has no `end`: the trial was cut off")
        complete = False
    elif complete:
        if error and "error" not in end:
            tally.problem(f"the copy's run raises ({error}); STORM's ended without an error")
        elif error:
            rep.add(f"STORM's run raises as the copy's does: {end['error']['type']}: {end['error']['text'][:160]} "
                    f"(the copy: {error})")
        elif "error" in end:
            tally.problem(f"STORM's run raised ({end['error']['type']}: {end['error']['text'][:160]}); the copy's "
                          "didn't")
    rep.add(f"predictor calls: {storm.calls}; requests matched: {pool.n}; served from STORM's cache: "
            f"{pool.cache_hits}")
    left = pool.left()
    if left and complete:
        tally.problem(f"not replayed: {len(left)} recorded request(s) (seq "
                      f"{', '.join(str(e.get('seq')) for e in left[:10])}{'…' if len(left) > 10 else ''})")
    world_left = len(world.retrieves) - len(world.used_retrieves), len(world.ranks) - len(world.used_ranks)
    if complete and any(world_left):
        tally.problem(f"world log entries the copy didn't use: {world_left[0]} retrieval(s), {world_left[1]} section "
                      "retrieval(s)")
    wire_problems = pool.wire_problems + pool.order_problems()
    for w in wire_problems:
        rep.add(f"wire: {w}")
    rep.add(verdict.token(tally.problems, complete, tally.same_bytes, tally.compared, what="requests"))
    rep.add(verdict.wire_coverage(tally.problems + len(wire_problems), 0, complete,
                                  "by content: each thread's order, each stage after the last, the SDK's resends"))
    # one engine log per predictor call, in the copy's order
    cli.write_log(getattr(opt, "log", None), Logs(storm.logs) if storm.logs else None)
    return rep.finish(tally.problems == 0 and not wire_problems, getattr(opt, "report", None))


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    raise SystemExit("live needs STORM's world (the vector store, the bge-m3 and MiniLM encoders, the threads): run "
                     "runs/2026-12-10-storm-rec1/mouseion_storm.py, which is STORM itself")


def replay_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--world")


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, replay_options=replay_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
