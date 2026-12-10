"""The runner's command line, the same in every entry:

    run.py replay <recording.jsonl> [--report FILE] [--log FILE] [entry options]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--effort E] [--log FILE]
                [--no-tools] [entry options]

`main` parses it and calls the entry's `replay(path, opt)` or `live(opt)`; an entry adds its own options through
`replay_options`, `live_options` or `options` (both modes). The twin of TypeScript's `harness.flags` and Rust's
`cli::flags`, which parse the same command line without argparse.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Callable, Iterable

Options = Callable[[argparse.ArgumentParser], None]


def main(argv: list[str], doc: str | None, replay: Callable[[str, argparse.Namespace], int],
         live: Callable[[argparse.Namespace], int], *, key_env: str = "OPENAI_API_KEY", model: str | None = None,
         effort: str | None = None, effort_choices: Iterable[str] | None = None,
         replay_options: Options | None = None, live_options: Options | None = None,
         options: Options | None = None) -> int:
    """Parse `argv` and run the mode. `model` is `--model`'s default (None: required); `effort` adds `--effort` with
    that default (None: no such option)."""
    ap = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    r = sub.add_parser("replay")
    r.add_argument("recording")
    r.add_argument("--report")
    r.add_argument("--log")
    lv = sub.add_parser("live")
    lv.add_argument("--task", required=True)
    lv.add_argument("--base-url", required=True)
    if model is None:
        lv.add_argument("--model", required=True)
    else:
        lv.add_argument("--model", default=model)
    lv.add_argument("--key-env", default=key_env)
    if effort is not None:
        lv.add_argument("--effort", default=effort, **({"choices": list(effort_choices)} if effort_choices else {}))
    lv.add_argument("--log")
    lv.add_argument("--no-tools", action="store_true")
    if replay_options:
        replay_options(r)
    if live_options:
        live_options(lv)
    if options:
        options(r)
        options(lv)
    opt = ap.parse_args(argv)
    return replay(opt.recording, opt) if opt.mode == "replay" else live(opt)


def task(text: str) -> str:
    """`--task`: the text, or a file's text when it starts with `@`."""
    return Path(text[1:]).read_text("utf-8") if text.startswith("@") else text


def model_id(name: str, prefix: str = "openai/") -> str:
    """The model id the wire carries: `--model` without a LiteLLM-style provider prefix."""
    return name[len(prefix):] if prefix and name.startswith(prefix) else name


def write_log(path: str | None, log: Any, more: str = "") -> None:
    """The run's log (and `more`, a child's log) to `--log`, when given and the run got that far."""
    if path and log is not None:
        Path(path).write_text(log.text() + more)
