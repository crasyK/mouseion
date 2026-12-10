#!/usr/bin/env python3
"""Bare runner for the Aider 0.86.2 rebuild: harness.yaml (+ commit.yaml, summary.yaml) on Fausth's Python engine,
Aider's wire as litellm 1.81.10 sends it (wire.py), its reply handling (tools.py).

    run.py replay <recording.jsonl> [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--effort high]
                [--root DIR] [--log FILE] [--no-tools]

replay checks a recording of the original Aider made by Mouseion's proxy (proxy/README.md). The copy plays Aider's
side: it renders every request from its own state of the chat (the `chunks` hook), parses each recorded reply the way
Aider does, applies the whole-file edits to its own copy of the files, makes the commit-message and summary requests
(commit.yaml, summary.yaml, launched by the `reply` hook) and the reflections. What only the machine knows comes from
the recording, as host values (NOTES.md gaps 3, 5, 6): the repo map, the files' contents when they enter the chat
and their order (a Python set), the files a reply names, the `git diff` of a commit and its hash, the lint report,
the scraped page of a URL, whether the summary thread starts and which side of its race it lands on. Two verdicts:
  - token-identical: every request the copy sends (main, commit, summary) equals Aider's, JSON-normalised, and the
    report says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), retries included, equals
    the recorded one. Aider sends nothing else to the endpoint.
Exit 0 when both verdicts hold.

live runs a task for real (never run in Mouseion's checks): Aider's state machine with the local folder as the
repository; edits are written only with --root (else kept in memory); the repo map and the lint report are empty
(gaps 3, 5). --no-tools keeps every edit in memory.

Ported from Aider 0.86.2 (Apache-2.0, Copyright Paul Gauthier).
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from fausth.harness import harness_errors  # noqa: E402
from fausth.launch import harness_binding  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, hook_with, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402

import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
COMMIT_SYSTEM_START = "You are an expert software engineer that generates concise"
SUMMARY_SYSTEM_START = "*Briefly* summarize"
LINT_START = "\n# Fix any errors below, if possible."
LANGUAGE = re.compile(r"\nReply in (.+)\.\n")


# ---------------------------------------------------------------- the harness file

def load(values: dict[str, str]) -> dict[str, Any]:
    """harness.yaml with commit.yaml and summary.yaml (`$include`) and the host's values; the two launched files are
    checked too."""
    h = load_harness(HARNESS, values)
    errors = [f"{sub}: {e}" for sub in ("commit", "summary") for e in harness_errors(hook_with(h, "reply")[sub])]
    if errors:
        raise SystemExit("invalid harness: " + "; ".join(errors))
    return h


def final_reminders(language: str) -> str:
    return f"Reply in {language}.\n" if language else ""


def commit_language(language: str) -> str:
    return f"\n- Is written in {language}." if language else ""


def msg(role: str, content: str) -> dict[str, str]:
    return {"role": role, "content": content}


# ---------------------------------------------------------------- Aider's chat (Coder) as the host keeps it

class GaveUp:
    """A main request Aider stopped retrying (an endpoint error): it keeps nothing and the turn ends."""
    text, reasoning, finish, length = "", "", "", False


class Job:
    """The summarizer thread (Coder.summarize_start/worker/end). The worker snapshots the history either before or
    after the commit note is appended (a race, research compaction.md §3): `a` and `b`."""

    def __init__(self, a: list[dict[str, str]]) -> None:
        self.a, self.b = list(a), list(a)
        self.ran = False
        self.used: list[dict[str, str]] | None = None  # the snapshot the requests show
        self.result: list[dict[str, str]] = []


class Chat:
    """Aider's state of the chat and what it does around each request and reply (base_coder.Coder, WholeFileCoder).
    `o` answers what only the machine knows (the oracle: the recording in replay, the folder in live); `side` sends
    a commit or summary request and returns the answer's content (None without one)."""

    def __init__(self, o: Any, language: str) -> None:
        self.o = o
        self.language = language
        self.done: list[dict[str, str]] = []
        self.cur: list[dict[str, str]] = []
        self.files: list[str] = []  # relative paths in the chat, in the order the next request shows them
        self.fs: dict[str, str] = {}  # current contents
        self.head: dict[str, str] = {}  # committed contents
        self.fence = tools.FENCES[0]
        self.pending_user: str | None = None
        self.num_reflections = 0
        self.job: Job | None = None
        self.last: Any = None  # the reply the engine was just handed (wire.Reply or GaveUp)
        self.notes: list[str] = []
        self.child_logs: list[Any] = []
        self.binding: dict[str, Any] = {}
        self.exiting = False  # the run has ended: Aider's main thread is gone, the interpreter shuts down

    # -- files
    def add_file(self, rel: str) -> None:
        if rel not in self.files:
            self.files.append(rel)

    def content(self, rel: str) -> str | None:
        """io.read_text: None for a file that can't be read as text (binary, missing); it isn't kept, so Aider
        reads it again whenever it re-enters the chat."""
        if rel not in self.fs:
            text = self.o.file_content(rel, self)
            if text is None:
                return None
            self.fs[rel] = text
            self.head.setdefault(rel, text)  # Harbor commits the task's files; Aider commits its edits
        return self.fs[rel]

    def ordered_files(self) -> list[str]:
        """Coder.get_abs_fnames_content: a file in the chat that can't be read is dropped from it ("Dropping …
        from the chat.") whenever the files are read (choose_fence, the chunks)."""
        for rel in list(self.files):
            if self.content(rel) is None:
                self.files.remove(rel)
                self.notes.append(f"{rel} can't be read as text: Aider drops it from the chat")
        self.files = self.o.order(list(self.files), self)
        return self.files

    def rel(self, path: str) -> str:
        root = self.o.root().rstrip("/")
        p = os.path.normpath(path if os.path.isabs(path) else os.path.join(root, path))
        if not (p == root or p.startswith(root + "/")):
            raise ValueError(f"{path!r} is outside the repository {root!r}")
        return os.path.relpath(p, root)

    def host_values(self) -> dict[str, str]:
        """FINAL_REMINDERS and the fence (Coder.choose_fence over the files in the chat), when a hook fires."""
        self.fence = tools.choose_fence([self.content(f) for f in self.ordered_files()])
        return {"FINAL_REMINDERS": final_reminders(self.language), "FENCE_OPEN": self.fence[0],
                "FENCE_CLOSE": self.fence[1]}

    # -- the user_prompt hook `message`: Coder.preproc_user_input
    def message(self, inp: dict[str, Any]) -> dict[str, Any]:
        task = inp["message"]
        for rel in self.o.task_mentions(task, self):  # check_for_file_mentions(inp); its text is not used here
            self.add_file(rel)
        urls = tools.find_urls(task)
        text = self.o.scraped(task, urls, inp["with"]["url_header"], self) if urls else task
        self.pending_user = text
        if text == task:
            return ALLOW
        return decision("replace", text=text)

    # -- the pre_request hook `chunks`: Coder.format_chat_chunks
    def render(self, inp: dict[str, Any]) -> dict[str, Any]:
        w = inp["with"]
        if self.pending_user is not None:  # send_message: cur_messages += [user]
            self.cur.append(msg("user", self.pending_user))
            self.pending_user = None
        self.summarize_end()
        out = [msg("user", w["example_user"]), msg("assistant", w["example_assistant"]),
               msg("user", w["switched_user"]), msg("assistant", w["switched_reply"])]
        repo = self.o.repo_map(self)
        if repo:
            out += [msg("user", w["repo_content_prefix"] + repo), msg("assistant", w["repo_reply"])]
        out += self.done
        files = self.ordered_files()
        if files:
            out += [msg("user", w["files_content_prefix"] + tools.files_content([(f, self.fs[f]) for f in files],
                                                                                 self.fence)),
                    msg("assistant", w["files_content_reply"])]
        elif repo:
            out += [msg("user", w["files_no_full_files_with_repo_map"]),
                    msg("assistant", w["files_no_full_files_with_repo_map_reply"])]
        else:
            out += [msg("user", w["files_no_full_files"]), msg("assistant", w["files_no_full_files_reply"])]
        cur = list(self.cur)
        if cur and cur[-1]["role"] == "user":  # reminder == "user": stuffed into the last user message
            cur[-1] = msg("user", cur[-1]["content"] + "\n\n" + w["reminder"])
        out += cur
        return decision("replace_context", system=w["system"], messages=keep_or_new(out, inp["context"]))

    # -- the stop hook `reply`: Coder.send_message after the reply
    def reply(self, inp: dict[str, Any]) -> dict[str, Any]:
        w = inp["with"]
        r = self.last
        content = r.text
        if content:  # add_assistant_reply_to_cur_messages
            self.cur.append(msg("assistant", content))
        if isinstance(r, GaveUp):
            self.notes.append("the endpoint failed and Aider gave up: the turn ends")
            return ALLOW
        if r.length:  # FinishReasonLength without prefill: exhausted
            if self.cur and self.cur[-1]["role"] == "user":
                self.cur.append(msg("assistant", w["exhausted_reply"]))
            self.notes.append("finish_reason length: Aider ends the turn without applying edits")
            return ALLOW
        reflected = None
        added = self.o.reply_mentions(content, self)
        if added:
            for rel in added:
                self.add_file(rel)
            reflected = w["added_files"].format(fnames=", ".join(added))
        else:
            edited, reflected = self.apply_updates(content)
            if edited:
                note = self.auto_commit(edited, inp) or w["no_repo"]
                self.move_back(note, w)
            if not reflected and edited:
                lint = self.o.lint(edited, self)
                if lint:
                    reflected = lint
        if not reflected:
            return ALLOW
        if self.num_reflections >= int(w["max_reflections"]):
            self.notes.append(f"Only {w['max_reflections']} reflections allowed, stopping.")
            return ALLOW
        self.num_reflections += 1
        self.pending_user = reflected
        return decision("continue", text=reflected, wrap=False)

    def apply_updates(self, content: str) -> tuple[list[str], str | None]:
        """Coder.apply_updates: parse, allowed_to_edit (under --yes: new files are created, files outside the chat
        are added to it), write. The edited names as the reply wrote them, in edit order."""
        try:
            chat = sorted(set(self.files))
            edits = tools.get_edits(content, chat, self.fence)
            names, seen = [], set()
            for path, _src, _new in edits:
                if path in seen:
                    continue
                seen.add(path)
                rel = self.rel(path)
                if not self.o.allowed(rel, self):
                    self.notes.append(f"skipped edits to {path} (gitignored)")
                    continue
                if rel not in self.files and rel not in self.fs:
                    self.fs[rel] = ""  # utils.touch_file, then `git add`
                self.add_file(rel)
                names.append(path)
            for path, _src, new in edits:
                if path in names:
                    self.fs[self.rel(path)] = new
            return names, None
        except tools.EditFormatError as e:
            return [], str(e)
        except ValueError as e:  # another exception while applying: its text is the reflection
            return [], str(e)

    def auto_commit(self, edited: list[str], inp: dict[str, Any]) -> str:
        """Coder.auto_commit → GitRepo.commit: the commit-message request(s) (weak model, then main: the same) and
        the note. No diff (the files equal HEAD) → no request, the no-edits note."""
        w = inp["with"]
        rels = [self.rel(p) for p in edited]
        if all(self.head.get(r) == self.fs[r] for r in rels):
            return w["no_edits"]
        diffs = self.o.diff(edited, self)
        user = tools.commit_user(tools.context_from_history(self.cur), diffs)
        answer = None
        for _model in ("weak", "main"):
            answer = self.side("commit", user, inp)
            if answer:
                break
        message = tools.commit_message(answer) or w["no_commit_message"]
        for r in rels:
            self.head[r] = self.fs[r]
        return w["committed"].format(hash=self.o.commit_hash(message, self), message=message)

    def move_back(self, note: str, w: dict[str, Any]) -> None:
        """Coder.move_back_cur_messages."""
        self.done += self.cur
        started = self.summarize_start(w)
        if note:
            self.done += [msg("user", note), msg("assistant", w["note_reply"])]
        if started:
            self.job.b = list(self.done)
        self.cur = []

    # -- the summarizer (Coder.summarize_*, history.ChatSummary)
    def summarize_start(self, w: dict[str, Any]) -> bool:
        if not self.o.too_big(self.done, self):
            return False
        self.summarize_end()
        self.job = Job(self.done)
        self.binding["summary_with"] = w
        return True

    def summarize_end(self) -> None:
        job, self.job = self.job, None
        if job is None:
            return
        if not job.ran:
            self.run_job(job)
        if job.used is job.b and self.done == job.b:
            self.done = job.result
            self.notes.append("the summary replaces the history (the worker copied it after the commit note)")
        else:
            self.notes.append("the summary is discarded (the worker copied the history before the commit note)")

    def run_job(self, job: Job) -> None:
        job.ran = True
        w = self.binding["summary_with"]
        snapshot = self.o.snapshot(job, self)
        job.used = snapshot
        try:
            res = self.summarize_real(snapshot, w, 0)
            if res and res[-1]["role"] != "assistant":
                res.append(msg("assistant", w["summary_reply"]))
            job.result = res
        except ValueError:
            job.result = []  # summarized_done_messages stays []

    def summarize_real(self, msgs: list[dict[str, str]], w: dict[str, Any], depth: int) -> list[dict[str, str]]:
        if len(msgs) <= 4 or depth > 3:
            return self.summarize_all(msgs, w)
        split = self.o.split(msgs, depth, self)
        if split is None:
            return self.summarize_all(msgs, w)
        split_index, keep = split
        tail = msgs[split_index:]
        summary = self.summarize_all(msgs[:keep], w)
        if self.o.fits(summary, tail, self):
            return summary + tail
        return self.summarize_real(summary + tail, w, depth + 1)

    def summarize_all(self, msgs: list[dict[str, str]], w: dict[str, Any]) -> list[dict[str, str]]:
        """ChatSummary.summarize_all: the weak model, then the main one (the same model here: an identical request)
        when the first gives None or raises. After Aider's main thread has ended (a --message run that ends while
        the summarizer thread waits for its answer), the interpreter's shutdown has begun: litellm's post-call
        logging (`executor.submit`) raises "cannot schedule new futures after [interpreter] shutdown" once the
        answer is in, summarize_all catches it and asks the next model, which fails the same way; the ValueError
        leaves summarized_done_messages [] (unused: Aider exits). Whether the answer came in before or after the
        shutdown began is timing: `o.after_shutdown`."""
        content = tools.summary_user(msgs)
        for _model in ("weak", "main"):
            answer = self.side("summary", content, {"with": w})
            if self.exiting and self.o.after_shutdown(self):
                self.notes.append("the summary answer came in after Aider's main thread ended: litellm can't "
                                  "schedule its logging (\"cannot schedule new futures after shutdown\"),"
                                  " Summarization failed for the model")
                continue
            if answer is not None:
                return [msg("user", w["summary_prefix"] + answer)]
        raise ValueError("summarizer unexpectedly failed for all models")

    # -- side requests: a launched run of commit.yaml or summary.yaml (spec §13.1)
    def side(self, kind: str, task: str, inp: dict[str, Any]) -> str | None:
        host = SideHost(self.o, kind)
        bind = harness_binding(host, lambda _inp: task, harness=lambda i: i["with"][kind],
                               values={"COMMIT_LANGUAGE": commit_language(self.language)},
                               on_log=self.child_logs.append)
        answer = bind(inp)
        if not answer.get("ok"):
            raise InfraFailure(f"the {kind} harness is not valid")
        return host.raw


class SideHost(Host):
    """The launched commit or summary run's host: its one request, not streamed."""

    def __init__(self, o: Any, kind: str) -> None:
        super().__init__()
        self.o, self.kind, self.raw = o, kind, None

    def call(self, id: str, input: Any) -> Any:
        raise InfraFailure(f"{id}: no binding in a {self.kind} run")

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        self.raw = self.o.side_request(self.kind, request)
        tried = self.o.attempts()
        return {"text": self.raw or "", **({"attempts": tried} if tried else {})}


def keep_or_new(out: list[dict[str, str]], context: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The `messages` of the replace_context: a message the engine's context already holds (same role and text, in
    order) is kept by index; the rest are new."""
    items, j = [], 0
    for m in out:
        k = next((k for k in range(j, len(context)) if context[k].get("role") == m["role"]
                  and context[k].get("text") == m["content"] and not context[k].get("tool_calls")), None)
        if k is None:
            items.append({"role": m["role"], "text": m["content"]})
        else:
            items.append({"keep": k})
            j = k + 1
    return items


# ---------------------------------------------------------------- replay

def kind_of(body: dict[str, Any]) -> str:
    if body.get("stream"):
        return "main"
    first = (body.get("messages") or [{}])[0].get("content")
    if isinstance(first, str) and first.startswith(COMMIT_SYSTEM_START):
        return "commit"
    if isinstance(first, str) and first.startswith(SUMMARY_SYSTEM_START):
        return "summary"
    return "other"


class Parsed:
    """A recorded main request cut into Aider's chunks (format_chat_chunks), for the host values it carries."""

    def __init__(self, body: dict[str, Any], w: dict[str, str], reminder: str) -> None:
        m = [x["content"] for x in body["messages"]]
        roles = [x["role"] for x in body["messages"]]
        self.system = m[0]
        i = 5
        self.repo = ""
        if len(m) > 6 and roles[5] == "user" and m[5].startswith(w["repo_content_prefix"]) and m[6] == w["repo_reply"]:
            self.repo, i = m[5][len(w["repo_content_prefix"]):], 7
        j = None
        for k in range(len(m) - 2, i - 1, -1):
            if roles[k] == "user" and roles[k + 1] == "assistant" and (
                    (m[k].startswith(w["files_content_prefix"]) and m[k + 1] == w["files_content_reply"])
                    or (m[k] == w["files_no_full_files"] and m[k + 1] == w["files_no_full_files_reply"])
                    or (m[k] == w["files_no_full_files_with_repo_map"]
                        and m[k + 1] == w["files_no_full_files_with_repo_map_reply"])):
                j = k
                break
        if j is None:
            raise ValueError("no chat-files message in the recorded request")
        self.files_text = m[j][len(w["files_content_prefix"]):] if m[j].startswith(w["files_content_prefix"]) else None
        self.done = [msg(roles[k], m[k]) for k in range(i, j)]
        self.cur = [msg(roles[k], m[k]) for k in range(j + 2, len(m))]
        self.last_user = ""
        if self.cur and self.cur[-1]["role"] == "user":
            t = self.cur[-1]["content"]
            self.last_user = t[:-len("\n\n" + reminder)] if t.endswith("\n\n" + reminder) else t

    def files(self, names: set[str] | None) -> list[tuple[str, str]]:
        """The files in the chat (order, contents): the fence is the one choose_fence picks for those contents."""
        if self.files_text is None:
            return []
        for fence in tools.FENCES:
            try:
                got = tools.parse_files_content(self.files_text, names, fence) if names else \
                    parse_any(self.files_text, fence)
            except ValueError:
                continue
            if tools.choose_fence([c for _, c in got]) == fence:
                return got
        raise ValueError("the recorded files message does not parse")


def parse_any(text: str, fence: tuple[str, str]) -> list[tuple[str, str]]:
    names = set(re.findall(r"\n([^\n]+)\n" + re.escape(fence[0]) + r"\n", text))
    return tools.parse_files_content(text, names, fence)


class Replay(Host):
    """The host and the oracle for a replay: Aider's recorded answers and the host values its requests carry."""

    def __init__(self, path: str) -> None:
        self.lines = recording.read_lines(path)
        self.reqs = recording.requests(self.lines, suffix="/chat/completions")
        if not self.reqs:
            raise SystemExit("no chat-completions request in the recording")
        for e in self.reqs:
            e["kind"] = kind_of(e["body"])
        mains = [e for e in self.reqs if e["kind"] == "main"]
        if not mains:
            raise SystemExit("no main request in the recording")
        first = mains[0]["body"]
        hit = LANGUAGE.search(first["messages"][0]["content"])
        self.language = hit.group(1) if hit else ""
        probe = load({"FINAL_REMINDERS": final_reminders(self.language), "FENCE_OPEN": "```", "FENCE_CLOSE": "```"})
        self.w_render = hook_with(probe, "chunks")
        self.k = 0
        self.rep = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; chat requests: {len(self.reqs)} "
                                  f"({', '.join(f'{n} {sum(e['kind'] == n for e in self.reqs)}' for n in ('main', 'commit', 'summary'))})")
        self.report = self.rep.lines  # the oracle's notes go between the request lines
        self.tally = compare.Tally("Aider", self.report)
        self.retries = 0
        self.tried: list[str] = []  # the requests sent again before the last answer (Fausth 0.7.3 `attempts`)
        self.expected: list[tuple[str, str, str]] = []
        self.ended = ""
        self.cfg = wire.WireConfig(model=first["model"], effort=first.get("reasoning_effort", ""))
        p0 = self.parsed(mains[0])
        text0 = p0.last_user
        cut = text0.find("\n\nHere is the content of ")
        super().__init__(text0[:cut] if cut >= 0 and tools.find_urls(text0[:cut]) else text0)
        self.first_files = p0.files(None)
        self.chat = Chat(self, self.language)
        self.used_hashes: set[tuple[int, str]] = set()
        self.shutdown_seen = False
        self.h: dict[str, Any] = {}

    def parsed(self, e: dict[str, Any]) -> Parsed:
        fence = tools.FENCES[0]
        try:
            fence = self.chat.fence
        except AttributeError:
            pass
        w = {k: v.replace("${FENCE_OPEN}", fence[0]).replace("${FENCE_CLOSE}", fence[1]) for k, v in self.w_render.items()}
        reminder = self._reminder(e)
        return Parsed(e["body"], w, reminder)

    def _reminder(self, e: dict[str, Any]) -> str:
        """The reminder as this request's system message carries it (its second part, with this request's fence)."""
        system = e["body"]["messages"][0]["content"]
        start = system.find("\nTo suggest changes to a file you MUST return the entire content")
        return system[start + 1:] if start >= 0 else ""

    # -- the recorded lines
    def next_main(self) -> dict[str, Any] | None:
        return next((e for e in self.reqs[self.k:] if e["kind"] == "main"), None)

    def next_kind(self) -> str:
        return self.reqs[self.k]["kind"] if self.k < len(self.reqs) else ""

    def exchange(self, text: str, mine: dict[str, Any], what: str) -> dict[str, Any] | None:
        """The copy's request against the next recorded one; failed answers are re-sent as Aider (and the OpenAI SDK
        inside it) does: an identical body (each an attempt the next `attempts()` hands over). Returns the answered
        line, or None when Aider gave up."""
        self.tried = []
        while True:
            if self.k >= len(self.reqs):
                self.ended = f"the recording ends before the copy's {what} request ({self.k + 1})"
                raise HostEnd(self.ended)
            e = self.reqs[self.k]
            self.k += 1
            self.expected.append(("POST", "/v1/chat/completions", text))
            self.tally.compare(f"request {self.k} (seq {e.get('seq')}, {what})", mine, text, e["body"], e["req_text"])
            if recording.answered(e):
                return e
            nxt = self.reqs[self.k] if self.k < len(self.reqs) else None
            if nxt is not None and nxt["req_text"] == e["req_text"]:
                self.retries += 1
                self.tried.append(f"seq {e.get('seq')}: no answer (status {e.get('status')}, "
                                  f"{e.get('error') or 'disconnected'})")
                self.report.append(f"  no answer (status {e.get('status')}, {e.get('error') or 'disconnected'}): "
                                   "Aider sends the same request again")
                continue
            self.report.append(f"  no answer (status {e.get('status')}, {e.get('error') or 'disconnected'}): "
                               "Aider gives up on this request")
            return None

    def attempts(self) -> list[str]:
        t, self.tried = self.tried, []
        return t

    # -- the engine's host
    def host_values(self) -> dict[str, str]:
        return self.chat.host_values()

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        body = wire.body(request, self.cfg, stream=True)
        e = self.exchange(wire.dumps(body), body, "main")
        tried = {"attempts": self.attempts()} if self.tried else {}
        if e is None:
            self.chat.last = GaveUp()
            return {"text": "", **tried}
        r = wire.parse_stream(e.get("resp_text") or "")
        self.chat.last = r
        if not r.received:
            self.report.append("  empty response (Aider: \"Empty response received from LLM\")")
        if r.ignored_tool_calls:
            self.report.append(f"  {r.ignored_tool_calls} tool-call chunk(s) ignored, as Aider ignores them")
        out: dict[str, Any] = {"text": r.text}
        if r.reasoning:
            out["reasoning"] = r.reasoning
        if r.finish:
            out["finish"] = r.finish
        return {**out, **tried}

    def side_request(self, kind: str, request: dict[str, Any]) -> str | None:
        body = wire.body(request, self.cfg, stream=False)
        e = self.exchange(wire.dumps(body), body, kind)
        return None if e is None else wire.parse_json(e.get("resp_text") or "")

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "aider_message":
            return self.chat.message(input)
        if id == "aider_render":
            return self.chat.render(input)
        if id == "aider_reply":
            return self.chat.reply(input)
        raise InfraFailure(f"no binding for {id}")

    # -- the oracle: host values from the recording
    def root(self) -> str:
        return "/app"

    def task_mentions(self, task: str, chat: Chat) -> list[str]:
        for rel, content in self.first_files:
            chat.fs[rel] = content
            chat.head[rel] = content
            self.report.append(f"  host value: {rel} is named in the task and enters the chat ({len(content)} characters)")
        return [rel for rel, _ in self.first_files]

    def scraped(self, task: str, urls: list[str], header: str, chat: Chat) -> str:
        e = self.next_main()
        text = self.parsed(e).cur[0]["content"] if e else task
        r = self._reminder(e) if e else ""
        if text.endswith("\n\n" + r) and len(self.parsed(e).cur) == 1:
            text = text[:-len("\n\n" + r)]
        if not any(text.startswith(task + "\n\n" + header.format(url=u)) for u in urls):
            self.report.append("  the recorded message has no scraped page after the task")
            return task
        self.report.append(f"  host value: the scraped page(s) of {len(urls)} URL(s), from the recorded message")
        return text

    def _next_files(self, chat: Chat) -> list[tuple[str, str]]:
        e = self.next_main()
        if e is None:
            return []
        try:
            return self.parsed(e).files(set(chat.files) | set(chat.fs))
        except ValueError:
            return []

    def file_content(self, rel: str, chat: Chat) -> str:
        got = dict(self._next_files(chat))
        if rel in got:
            self.report.append(f"  host value: the contents of {rel} ({len(got[rel])} characters) as it enters the chat")
            return got[rel]
        if self.next_main() is not None:
            self.report.append(f"  host value: {rel} is not in the next recorded request: it can't be read as text "
                               "(io.read_text gives None)")
            return None
        self.report.append(f"  the contents of {rel} are not in the next recorded request")
        return ""

    def order(self, files: list[str], chat: Chat) -> list[str]:
        if len(files) < 2:
            return files
        rec = [r for r, _ in self._next_files(chat)]
        return rec if sorted(rec) == sorted(files) else files

    def repo_map(self, chat: Chat) -> str:
        e = self.next_main()
        repo = self.parsed(e).repo if e else ""
        if repo:
            self.report.append(f"  host value: the repo map ({len(repo)} characters)")
        return repo

    def reply_mentions(self, content: str, chat: Chat) -> list[str]:
        e = self.next_main()
        if e is None or self.next_kind() != "main":
            return []
        last = self.parsed(e).last_user
        prefix, _, suffix = hook_with(self.h, "reply")["added_files"].partition("{fnames}")
        if not (last.startswith(prefix) and last.endswith(suffix)):
            return []
        names = last[len(prefix):len(last) - len(suffix)].split(", ")
        basenames = {os.path.basename(f) for f in chat.files}
        if not set(names) <= tools.file_mentions(content, set(names), basenames):
            self.report.append(f"  the reply does not name {names} as Aider's get_file_mentions would")
        self.report.append(f"  host value: the reply names repo file(s) {', '.join(names)} (the tracked files)")
        return names

    def allowed(self, rel: str, chat: Chat) -> bool:
        return True

    def diff(self, edited: list[str], chat: Chat) -> str:
        e = self.reqs[self.k] if self.k < len(self.reqs) else None
        if e is None or e["kind"] != "commit":
            return ""
        user = e["body"]["messages"][1]["content"]
        head = tools.commit_user(tools.context_from_history(chat.cur), "")
        if not user.startswith(head):
            return ""
        self.report.append(f"  host value: git diff of {', '.join(edited)} ({len(user) - len(head)} characters)")
        return user[len(head):]

    def commit_hash(self, message: str, chat: Chat) -> str:
        """The hash in the commit note, wherever a later request shows it: as a message of the history, or inside
        a summary request's text."""
        pat = re.compile(r"(?:\A|\n)I committed the changes with git hash ([0-9a-f]{7,40}) & commit msg: "
                         + re.escape(message) + r"(?:\n|\Z)")
        for i, e in enumerate(self.reqs[self.k:], self.k):
            for m in e["body"].get("messages", []):
                hit = pat.search(m["content"]) if isinstance(m.get("content"), str) else None
                if hit and (i, hit.group(1)) not in self.used_hashes:
                    self.used_hashes.add((i, hit.group(1)))
                    self.report.append(f"  host value: the commit's hash {hit.group(1)}")
                    return hit.group(1)
        return "0000000"

    def lint(self, edited: list[str], chat: Chat) -> str:
        e = self.next_main()
        if e is None:
            return ""
        last = self.parsed(e).last_user
        if last.startswith(LINT_START):
            self.report.append(f"  host value: the lint report on {', '.join(edited)} ({len(last)} characters)")
            return last
        return ""

    def too_big(self, done: list[dict[str, str]], chat: Chat) -> bool:
        if self.next_kind() == "summary":
            self.report.append("  host value: the history is over the summary threshold (a summary request follows)")
            return True
        return False

    def _summary_text(self) -> str:
        e = self.reqs[self.k] if self.k < len(self.reqs) else None
        return e["body"]["messages"][1]["content"] if e and e["kind"] == "summary" else ""

    def snapshot(self, job: Job, chat: Chat) -> list[dict[str, str]]:
        text = self._summary_text()
        for name, snap in (("before", job.a), ("after", job.b)):
            if tools.summary_user(snap) == text or any(tools.summary_user(snap[:k]) == text for k in range(1, len(snap))):
                if name == "before" and job.a != job.b and any(
                        tools.summary_user(job.b[:k]) == text for k in range(1, len(job.b) + 1)):
                    e = self.next_main()  # both fit: the next request says whether the summary was kept
                    if e is not None and self.parsed(e).done[:1] and self.parsed(e).done[0]["content"].startswith(
                            hook_with(self.h, "reply")["summary_prefix"]):
                        name, snap = "after", job.b
                self.report.append(f"  host value: the summarizer copied the history {name} the commit note")
                return snap
        return job.a

    def split(self, msgs: list[dict[str, str]], depth: int, chat: Chat) -> tuple[int, int] | None:
        text = self._summary_text()
        if tools.summary_user(msgs) == text:
            return None
        for k in range(len(msgs) - 1, 0, -1):
            if tools.summary_user(msgs[:k]) == text:
                self.report.append(f"  host value: the summarizer splits after message {k} of {len(msgs)} (token counts)")
                return k, k
        return None

    def fits(self, summary: list[dict[str, str]], tail: list[dict[str, str]], chat: Chat) -> bool:
        return self.next_kind() != "summary"

    def after_shutdown(self, chat: Chat) -> bool:
        """The summary answer came in after the shutdown began: the summary request is sent again, identical (the
        second model). Once the shutdown has begun every later answer fails too."""
        if self.shutdown_seen:
            return True
        prev = self.reqs[self.k - 1] if self.k else None
        e = self.reqs[self.k] if self.k < len(self.reqs) else None
        if prev is not None and e is not None and e["kind"] == "summary" and e["req_text"] == prev["req_text"]:
            self.shutdown_seen = True
            self.report.append("  host value: the summary answer came in after Aider's run ended (an identical "
                               "summary request follows)")
            return True
        return False


def replay(path: str, opt: argparse.Namespace) -> int:
    r = Replay(path)
    rep, t = r.rep, r.tally
    fence = tools.choose_fence([c for _, c in r.first_files])
    r.h = load({"FINAL_REMINDERS": final_reminders(r.language), "FENCE_OPEN": fence[0], "FENCE_CLOSE": fence[1]})
    rep.add(f"model {r.cfg.model}, reasoning_effort {r.cfg.effort or '(none)'}; language "
            f"{r.language or '(none)'}; files in the chat at the start: {len(r.first_files)}")
    log = None
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    complete = False
    if reason == "stop":
        try:  # the interpreter waits for the summarizer thread before Aider exits
            r.chat.exiting = True
            if r.chat.job is not None and not r.chat.job.ran:
                r.chat.run_job(r.chat.job)
            complete = True
        except HostEnd:
            pass
        except Exception as e:  # noqa: BLE001
            t.problem(f"error: {type(e).__name__}: {e}")
        rep.add(*[f"  {n}" for n in r.chat.notes])
        rep.add("the copy ends where Aider's run does (stop)")
    elif reason == "host_end":
        rep.add(f"the copy ends where the recording does: {r.ended}")
    else:
        t.problem(f"run stopped ({reason}){': ' + r.ended if r.ended else ''}")
    if r.k < len(r.reqs):
        t.problem(f"not replayed: {len(r.reqs) - r.k} chat request(s)")
    if r.retries:
        rep.add(f"{r.retries} request(s) re-sent after a failed answer")
    return replays.finish(rep, t, complete, r.expected, r.lines, "Aider", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

class LiveOracle:
    """The machine's answers in a live run: the folder (a git repository) at --root, or memory only."""

    def __init__(self, opt: argparse.Namespace, cfg: wire.WireConfig, key: str) -> None:
        self.opt, self.cfg, self.key = opt, cfg, key
        self.url = opt.base_url.rstrip("/") + "/chat/completions"
        self._root = os.path.abspath(opt.root or ".")
        self.write = bool(opt.root) and not opt.no_tools

    def _git(self, *args: str) -> str:
        try:
            return subprocess.run(["git", *args], cwd=self._root, capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.SubprocessError):
            return ""

    def _tracked(self) -> set[str]:
        return set(x for x in self._git("ls-files").split("\n") if x)

    def root(self) -> str:
        return self._root

    def task_mentions(self, task: str, chat: Chat) -> list[str]:
        return sorted(tools.file_mentions(task, self._tracked(), set()))

    def scraped(self, task: str, urls: list[str], header: str, chat: Chat) -> str:
        return task + "".join("\n\n" + header.format(url=u) for u in urls)  # no scraper here (gap 5)

    def file_content(self, rel: str, chat: Chat) -> str | None:
        try:
            return Path(self._root, rel).read_text("utf-8")
        except (OSError, UnicodeError):
            return None

    def order(self, files: list[str], chat: Chat) -> list[str]:
        return files

    def repo_map(self, chat: Chat) -> str:
        return ""  # no tree-sitter repo map here (gap 3)

    def reply_mentions(self, content: str, chat: Chat) -> list[str]:
        addable = self._tracked() - set(chat.files)
        return sorted(tools.file_mentions(content, addable, {os.path.basename(f) for f in chat.files}))

    def allowed(self, rel: str, chat: Chat) -> bool:
        return not self._git("check-ignore", rel).strip()

    def diff(self, edited: list[str], chat: Chat) -> str:
        if self.write:
            for p in edited:
                Path(self._root, chat.rel(p)).write_text(chat.fs[chat.rel(p)], "utf-8")
            return self._git("diff", "HEAD", "--", *edited)
        return "".join(f"Added {p}\n" for p in edited)

    def commit_hash(self, message: str, chat: Chat) -> str:
        if not self.write:
            return "0000000"
        self._git("add", "--", *chat.files)
        self._git("commit", "-q", "-m", message)
        return self._git("rev-parse", "--short=7", "HEAD").strip()

    def lint(self, edited: list[str], chat: Chat) -> str:
        return ""  # no linter here (gap 5)

    @staticmethod
    def _tokens(msgs: list[dict[str, str]]) -> int:
        return sum(len(m["content"]) // 4 + 4 for m in msgs)  # stand-in for litellm.token_counter (gap 6)

    def too_big(self, done: list[dict[str, str]], chat: Chat) -> bool:
        return self._tokens(done) > 1024

    def snapshot(self, job: Job, chat: Chat) -> list[dict[str, str]]:
        return job.a

    def split(self, msgs: list[dict[str, str]], depth: int, chat: Chat) -> tuple[int, int] | None:
        tail, split = 0, len(msgs)
        for i in range(len(msgs) - 1, -1, -1):
            t = self._tokens([msgs[i]])
            if tail + t < 512:
                tail, split = tail + t, i
            else:
                break
        while msgs[split - 1]["role"] != "assistant" and split > 1:
            split -= 1
        return None if split <= 4 else (split, split)

    def fits(self, summary: list[dict[str, str]], tail: list[dict[str, str]], chat: Chat) -> bool:
        return self._tokens(summary) + self._tokens(tail) < 1024

    def after_shutdown(self, chat: Chat) -> bool:
        return True  # a model takes seconds, Aider's run ends in milliseconds after the summary starts

    # Aider's send_completion loop: a failure (Aider's retry_exceptions; here any) waits 0.25 s, doubling while the
    # wait stays within 60 s, then Aider gives up
    RETRY = lives.Retry(tries=9, statuses=frozenset(range(0, 600)), wait=lambda n: 0.125 * 2 ** (n + 1))

    def post(self, body: dict[str, Any]) -> str | None:
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"}
        try:
            return lives.post(self.url, wire.dumps(body), headers, retry=self.RETRY)
        except InfraFailure:
            return None

    def side_request(self, kind: str, request: dict[str, Any]) -> str | None:
        text = self.post(wire.body(request, self.cfg, stream=False))
        return None if text is None else wire.parse_json(text)


def live(opt: argparse.Namespace) -> int:
    cfg = wire.WireConfig(model=cli.model_id(opt.model), effort=opt.effort)
    o = LiveOracle(opt, cfg, os.environ.get(opt.key_env, ""))
    language = ""  # a container locale (C.UTF-8): no "Reply in" line
    chat = Chat(o, language)
    h = load({"FINAL_REMINDERS": final_reminders(language), "FENCE_OPEN": "```", "FENCE_CLOSE": "```"})

    class Live(Host):
        def host_values(self) -> dict[str, str]:
            return chat.host_values()

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            text = o.post(wire.body(request, cfg, stream=True))
            if text is None:
                chat.last = GaveUp()
                return {"text": ""}
            chat.last = wire.parse_stream(text)
            return {"text": chat.last.text}

        def call(self, id: str, input: Any) -> dict[str, Any]:
            return {"aider_message": chat.message, "aider_render": chat.render, "aider_reply": chat.reply}[id](input)

    log = run(h, Live(cli.task(opt.task)))
    chat.exiting = True
    if chat.job is not None and not chat.job.ran:
        chat.run_job(chat.job)
    return lives.finish(log, opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, effort="",
                    live_options=lambda p: p.add_argument("--root", default=""))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
