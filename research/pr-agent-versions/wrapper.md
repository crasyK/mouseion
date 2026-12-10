# PR-Agent 0.51.0: the wrapper (runs/2026-12-10-pr-agent-rec1/)

- `mouseion_pra.py`: sets the run's settings as environment variables (local provider, the model, no fallback,
  effort high, the context size, LiteLLM's local price list), patches **observers** on GitPython (decision 32: the
  world below PR-Agent's own code) and calls `pr_agent.cli.run(inargs=argv)`. Nothing in PR-Agent changes. The world
  log (JSON lines): `command` (argv, head branch and sha, date, settings), `diff` (every `Diffable.diff` item: paths,
  flags, both blobs' modes and texts, the patch), `commits` (`Repo.iter_commits` messages), `tree`
  (`Tree.traverse` paths), `lookup` (`Tree / path`: found and text, or not), `end` (exit, date).
- `trial.py` (the container's entry point): clones the task's bundle, makes `main` a local branch, runs the task's
  commands in order, each a process of its own, into one world log; one recording per trial.
- Container: `python:3.12-slim` by digest, git, the hash-locked dependencies; on an internal Docker network with a
  placeholder key; the key forwarder (`keyfwd.py`) adds the proxy key (decision 34's pattern, though PR-Agent runs no
  model code).
