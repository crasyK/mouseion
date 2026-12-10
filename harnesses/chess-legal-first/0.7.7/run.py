"""The bare runner of chess-legal-first: the harness on Fausth's Python command-line host (spec §13), its tools
bound to `chess_tools.py` in this folder, one model behind an OpenAI-compatible endpoint.

    run.py live [--deployment FILE] [--user TEXT]... [--fen FEN] [--log FILE] [--requests FILE] [--quiet]

Without --user the user messages are read from stdin, one per non-blank line. The deployment (default:
deployment.kit.yaml) names no endpoint: `${NAME}` and `${NAME:-default}` in its `model` strings are filled in from
the environment here, and the key stays in the variable its `api_key_env` names.

How the bindings find `chess_tools`: Fausth 0.7.7's host (the `fausth/` submodule's pin) imports a script binding's
module by name, so this runner puts this folder on `sys.path` (the small loader). Fausth after 0.7.7 also looks for
`<module>.py` next to the deployment file, which finds the same file without the loader.
There are no recordings: this is a native harness, not a rebuild, so `replay` doesn't exist and verify skips it.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterator

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))  # the loader: `chess_tools:<fn>` bindings import this folder's chess_tools.py

from fausth.engine import run  # noqa: E402
from fausth.harness import harness_errors, read_harness  # noqa: E402
from fausth.host import CliHost, DeploymentError, load_deployment  # noqa: E402
from fausth.values import canonical  # noqa: E402

HARNESS = HERE / "harness.yaml"
DEPLOYMENT = HERE / "deployment.kit.yaml"
_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def expand(text: str, env: dict[str, str] | os._Environ[str] = os.environ) -> str:
    """`${NAME}` and `${NAME:-default}` from the environment; an unset NAME without a default is an error."""
    def one(m: re.Match[str]) -> str:
        value = env.get(m.group(1)) or m.group(2)
        if value is None:
            raise DeploymentError(f"the environment variable {m.group(1)} is not set")
        return value
    return _VAR.sub(one, text)


def harness() -> dict[str, Any]:
    value = read_harness(HARNESS.read_text("utf-8"))
    errors = harness_errors(value)
    if errors:
        raise ValueError("invalid harness: " + "; ".join(errors))
    return value


def deployment(path: Path, h: dict[str, Any], fen: str | None = None) -> dict[str, Any]:
    """The deployment with the environment filled into its model strings (and a start position, if given)."""
    d = load_deployment(path, h)
    d["model"] = {k: expand(v) if isinstance(v, str) else v for k, v in d["model"].items()}
    if fen:
        d["state"] = {**d.get("state", {}), "fen": fen}
    return d


def host(d: dict[str, Any], path: Path, h: dict[str, Any], user: Iterator[str], verbose: bool = True) -> CliHost:
    return CliHost(d, path.parent, user, timeout_ms=h.get("limits", {}).get("timeout_ms"), verbose=verbose)


def live(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="run.py live")
    p.add_argument("--deployment", type=Path, default=DEPLOYMENT)
    p.add_argument("--user", action="append", help="a user message (repeatable); default: stdin lines")
    p.add_argument("--fen", help="start from this position instead of the deployment's")
    p.add_argument("--log", help="write the log (JSON Lines) here")
    p.add_argument("--requests", help="write the rendered requests (JSON Lines) here")
    p.add_argument("--quiet", action="store_true")
    args = p.parse_args(argv)
    h = harness()
    try:
        d = deployment(args.deployment, h, args.fen)
        user = iter(args.user) if args.user else (line.rstrip("\n") for line in sys.stdin if line.strip())
        cli = host(d, args.deployment, h, user, verbose=not args.quiet)
    except (DeploymentError, OSError, ValueError) as e:
        print(f"invalid deployment: {e}", file=sys.stderr)
        return 2
    log = run(h, cli)
    if args.log:
        Path(args.log).write_text(log.text(), "utf-8", newline="\n")
    if args.requests:
        Path(args.requests).write_text("".join(canonical(r) + "\n" for r in cli.requests), "utf-8", newline="\n")
    reason = log.entries[-1]["reason"]
    if reason in ("infra_failure", "host_end") and cli.failure:
        print(f"{reason}: {cli.failure}", file=sys.stderr)
    board = cli.state.get("board")
    print(f"run_end: {reason} after {sum(1 for e in log.entries if e['type'] == 'assistant')} model responses"
          + (f"; position: {board.fen()}" if board is not None else ""), file=sys.stderr)
    return 0 if reason == "stop" else 1


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "live":
        print(__doc__, file=sys.stderr)
        return 2
    return live(argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
