"""PR-Agent 0.51.0's bare runner: the Fausth engine (harness.yaml) plus what PR-Agent's own code does around it.

    run.py replay <recording.jsonl> --world <mouseion-world.jsonl> [--report F] [--log F]
    run.py live --task "/review" --base-url URL --model M --repo DIR [--target main] [--no-tools]   (never run)

replay walks one trial of the recording run (runs/2026-12-10-pr-agent-rec1/): the world log holds each PR-Agent
command the trial ran (one process each: `describe`, `review`, `improve`, `ask …`) with what GitPython answered it;
the recording holds every request of the trial. For each command the copy rebuilds the PR's texts from the world
(prdiff.py: files, languages, description, extended diff), renders the command's templates (prompts.yaml) through
the hook `command`, and compares its request with the next recorded one: token-identical (each request's JSON) and
wire-identical (the request sequence, PR-Agent's resends included). Exit 0 when both hold.

live builds the same requests from a local repository (GitPython, as the local provider reads it) and posts them;
Mouseion's checks never run it.

Ported from PR-Agent 0.51.0 (MIT License, Copyright (c) 2026 The PR Agent).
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

from jinja2 import StrictUndefined  # noqa: E402
from jinja2.sandbox import SandboxedEnvironment  # noqa: E402

from fausth.engine import HostEnd, run  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.harness import decision, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402

import prdiff  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
TEMPLATES = {"review": "review", "review_pr": "review", "improve": "review", "improve_code": "review",
             "describe": "describe", "describe_pr": "describe", "ask": "ask", "ask_question": "ask"}
MARKER_PLACEHOLDER = "_NONCE>>>"


def render(spec: dict[str, Any], values: dict[str, Any]) -> tuple[str, str]:
    """PR-Agent's rendering (AttemptTokenBudget.fit_prompt_variable): SandboxedEnvironment(undefined=StrictUndefined),
    the system and the user template over the same variables."""
    env = SandboxedEnvironment(undefined=StrictUndefined)
    v = {**spec["vars"], **values}
    system = env.from_string(spec["system"]).render(v)
    user = env.from_string(spec["user"]).render(v)
    if MARKER_PLACEHOLDER in system or MARKER_PLACEHOLDER in user:
        raise prdiff.NotCovered("a prompt-boundary marker reaches the request (its nonce is random per run)")
    return system, user


def command_values(name: str, argv: list[str], pr: prdiff.PR, date: str) -> dict[str, Any]:
    """The per-PR variables of one command (pr_reviewer.py, pr_description.py, pr_questions.py __init__)."""
    tmpl = TEMPLATES[name]
    v: dict[str, Any] = {"title": pr.title, "branch": pr.head, "language": pr.language,
                         "description": prdiff.description(pr.messages, tmpl)}
    if tmpl == "review":
        diff, deleted = prdiff.pr_diff(pr, line_numbers=True)
        v.update(num_pr_files=len(pr.files), date=date, diff=prdiff.review_notices(diff, pr, deleted))
    elif tmpl == "describe":
        v.update(include_file_summary_changes=len(pr.files) <= prdiff.COLLAPSIBLE_FILE_LIST_THRESHOLD,
                 diff=prdiff.pr_diff(pr, line_numbers=False)[0])
    else:
        v.update(questions=" ".join(argv), diff=prdiff.pr_diff(pr, line_numbers=False)[0])
    return v


class Pra(Host):
    """One PR-Agent command around the engine: the hook `command` renders the request; `send` is the world's."""

    def __init__(self, name: str, argv: list[str], pr: prdiff.PR, date: str, model: str) -> None:
        super().__init__(f"/{name}" + (" " + " ".join(argv) if argv else ""), {"COMMAND": name})
        self.name, self.argv, self.pr, self.date = name, argv, pr, date
        self.cfg = wire.WireConfig(model=model)
        self.reply: dict[str, Any] | None = None
        self.notes: list[str] = []

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id != "pra_command":
            return {"ok": False, "error": f"unknown binding {id}"}
        if self.reply is not None:   # the run ends after the one reply (never reached: a text reply ends the turn)
            return decision("end", text="PR-Agent's command made its one request")
        spec = input["with"][TEMPLATES[self.name]]
        values = command_values(self.name, self.argv, self.pr, self.date)
        system, user = render(spec, values)
        prdiff.check_fits(system, user)
        return decision("replace_context", messages=[{"role": "user", "text": user}], system=system)

    def send(self, body: dict[str, Any]) -> tuple[dict[str, Any], list[str]]: ...

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        e, attempts = self.send(wire.body(request, self.cfg))
        self.reply = e
        return {"text": wire.content(e), **({"attempts": attempts} if attempts else {})}


# ---------------------------------------------------------------- replay

def commands_of(path: str) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """The world log's commands, each with the entries up to its `end`."""
    out: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    for line in Path(path).read_text("utf-8").splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        if e["kind"] == "command":
            out.append((e, []))
        elif out:
            out[-1][1].append(e)
    return out


def split_argv(argv: list[str]) -> tuple[str, list[str]]:
    """`--pr_url=main review` → ("review", []); options before the command aren't covered."""
    rest = [a for a in argv if not a.startswith("--pr_url")]
    if not rest or rest[0].startswith("-"):
        raise prdiff.NotCovered(f"command line {argv!r}")
    name = rest[0].lstrip("/").lower()
    if name not in TEMPLATES:
        raise prdiff.NotCovered(f"command {name!r} (only review, improve, describe, ask are rebuilt)")
    return name, rest[1:]


def replay(path: str, opt: argparse.Namespace) -> int:
    if not opt.world:
        raise SystemExit("replay needs --world <mouseion-world.jsonl> (the launcher's log of the same trial)")
    h = load_harness(HARNESS)
    # the proxy writes a line when the answer ends; seq is the order the requests arrived (PR-Agent's order): a
    # request abandoned at its timeout is written after the resend that followed it
    lines = sorted(recording.read_lines(path), key=lambda e: int(e.get("seq") or 0))
    chats = recording.requests(lines, suffix="/chat/completions")
    cmds = commands_of(opt.world)
    rep = verdict.Report(f"recording: {path}", f"world log: {opt.world}",
                         f"lines: {len(lines)}; chat requests: {len(chats)}; commands: {len(cmds)}")
    tally = compare.Tally("pr-agent", lines=rep.lines)
    stream = replays.Stream(chats, tally, resend=False,
                            label=lambda n, e: f"request {n} (seq {e['seq']}, {label[0]})")
    label = [""]
    logs: list[Any] = []
    complete = True
    for cmd, entries in cmds:
        try:
            name, argv = split_argv(cmd["argv"])
            pr = prdiff.pr_from_world(cmd, entries)
        except prdiff.NotCovered as ex:
            tally.problem(f"command {cmd['argv']}: not covered: {ex}")
            complete = False
            break
        end = next((e for e in entries if e["kind"] == "end"), {})
        if end.get("date") and end["date"] != cmd["date"]:
            rep.add(f"  {name}: the date changed during the command ({cmd['date']} → {end['date']}); the copy uses "
                    "the first")
        label[0] = name
        model = cmd["settings"]["CONFIG__MODEL"].removeprefix("openai/")
        host = Pra(name, argv, pr, cmd["date"], model)
        host.send = lambda body, host=host: wire.send(stream, body, host.notes)
        rep.add(f"command {name}{' ' + ' '.join(argv) if argv else ''}: {len(pr.files)} file(s), language "
                f"{pr.language or '(none)'}, filtered {pr.filtered_names or 'none'}")
        try:
            log = run(h, host)
            logs.append(log)
            reason = run_end(log)
        except prdiff.NotCovered as ex:
            tally.problem(f"command {name}: not covered: {ex}")
            complete = False
            break
        except Exception as ex:  # noqa: BLE001
            reason = f"error: {type(ex).__name__}: {ex}"
        rep.add(*host.notes)
        if isinstance(reason, str) and reason.startswith("error"):
            tally.problem(f"command {name}: {reason}")
        if host.reply is None:
            if stream.ended:
                rep.add(f"the copy ends where the recording does: {stream.ended}")
                complete = False
                break
            tally.problem(f"command {name}: the copy sent no request ({reason})")
        elif wire.failed(host.reply):
            rep.add(f"  {name}: PR-Agent's request failed for good ({wire.status_text(host.reply)}): the command "
                    "fails, the next one starts")
        rep.add(f"  {name}: ends ({reason})")
    if stream.left():
        tally.problem(f"not replayed: {stream.left()} chat request(s)")
    log_text = "\n".join(json.dumps(x, default=str) for x in logs) if logs else None
    return replays.finish(rep, tally, complete, stream.expected, lines, "pr-agent", opt, log_text,
                          what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    import datetime

    import git  # GitPython, as the local provider reads the repository

    h = load_harness(HARNESS)
    repo = git.Repo(opt.repo)
    head = repo.head.commit
    base = repo.merge_base(head, repo.branches[opt.target])[0]
    items = []
    for d in head.diff(base, create_patch=True, R=True):
        def blob(b):
            return None if b is None else {"mode": b.mode, "text": b.data_stream.read().decode("utf-8")}
        items.append({"a_path": d.a_path, "b_path": d.b_path, "new_file": d.new_file, "deleted_file": d.deleted_file,
                      "renamed_file": d.renamed_file, "a_blob": blob(d.a_blob), "b_blob": blob(d.b_blob),
                      "diff": {"text": d.diff.decode("utf-8")}})
    entries = [{"kind": "diff", "items": items},
               {"kind": "tree", "items": [[i.path, i.type] for i in repo.tree().traverse()]},
               {"kind": "commits", "messages": [c.message for c in repo.iter_commits(opt.target + "..HEAD")]}]
    cmd = {"head": None if repo.head.is_detached else repo.head.ref.name, "head_sha": head.hexsha}
    name, argv = split_argv(opt.task.split())
    pr = prdiff.pr_from_world(cmd, entries)
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    retry = lives.Retry(tries=5, statuses={lives.NO_ANSWER, 429} | lives.SERVER_ERRORS, wait=lambda n: min(20, 2 ** n))
    host = Pra(name, argv, pr, datetime.datetime.now().strftime("%Y-%m-%d"), cli.model_id(opt.model))

    def send(body):
        text = lives.post(url, wire.dumps(body), headers, retry=retry, timeout=120)
        return {"status": 200, "resp_text": text}, []
    host.send = send
    return lives.finish(run(h, host), opt.log)


def options(p: argparse.ArgumentParser) -> None:
    pass


def replay_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--world")


def live_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo", default=".")
    p.add_argument("--target", default="main")


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, replay_options=replay_options, live_options=live_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
