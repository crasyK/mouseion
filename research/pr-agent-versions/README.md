# PR-Agent: versions and how it starts

Specialized round 2, batch 1 (decision 35): the code-review entry (`research/specialized/README.md`, row 6).

## The pin

| Item | Value |
|---|---|
| Project | PR-Agent (github.com/qodo-ai/pr-agent), Python |
| Version | **0.51.0** (survey pin; PyPI release 2026-11-30) |
| Tag | `v0.51.0`, commit `e34269a5faca6de7c5ef29b0a8eee417ee3019d0` |
| sdist | `pr_agent-0.51.0.tar.gz`, sha256 `9ed88b64f77c328add7ed4de240c600937fb3b113fa4abb41a62ed4c1ec7c227` |
| wheel | `pr_agent-0.51.0-py3-none-any.whl`, sha256 `32f7169d…` (PyPI) |
| Licence | MIT, "Copyright (c) 2026 The PR Agent" (full notice in `harnesses/pr-agent/0.51.0/NOTES.md`) |
| Python | ≥ 3.12 |
| Lock | `runs/2026-12-10-pr-agent-rec1/requirements-lock-py312.txt`: `uv pip compile pr-agent==0.51.0 --python-version 3.12 --exclude-newer 2026-12-01 --generate-hashes`, 2026-12-10 (litellm 1.110.1, openai 3.62.0, httpx 0.29.0, tiktoken 0.14.0, jinja2 3.1.6, dynaconf 3.3.5, gitpython 3.2.1, aiohttp 3.14.5) |

The static check ran with the lock and, first, with an unpinned install of 2026-12-10 (openai 3.66.0): the same
bytes either way.

## How it starts

`pr-agent --pr_url=<url> <command> [args]` (console script → `pr_agent.cli.run`). With `config.git_provider=local`
the `--pr_url` is the **target branch** and the PR is the checked-out head branch of the repository in the current
directory (`pr_agent/git_providers/local_git_provider.py`). Settings are Dynaconf: the packaged TOML files, then
environment variables `SECTION__KEY` (no prefix). Commands (`pr_agent/agent/pr_agent.py`): `review` (`review_pr`),
`improve` (`improve_code`; since 0.51 an alias of review: the same request, an alias notice in the output),
`describe` (`describe_pr`), `ask` (`ask_question`), and others not covered (`update_changelog`, `add_docs`,
`generate_labels`, `help_docs`, `similar_issue`), outside the brief's three.

The model: `config.model = openai/z-ai/glm-5.3-flash` with `openai.api_base` and `openai.key`; LiteLLM's OpenAI
provider sends it through the OpenAI SDK's `AsyncOpenAI` (`client.chat.completions.create`, `with_raw_response`).

## Files here

| File | What |
|---|---|
| `prompt-assembly.md` | the three prompts: templates, variables, what each command fills |
| `diff-assembly.md` | how the diff text is made (the token-aware path, which every task took in full) |
| `request-assembly.md` | the wire: body, headers, retries |
| `tool-results.md`, `side-calls.md`, `compaction.md`, `memory.md` | none, with why |
| `wrapper.md` | the launcher, the world log, the container |
| `system-prompt-0.51.0-{review,describe,ask}.txt` | the system prompts as sent (review: the smoke; describe/ask: numba__10390 in the static check) |
| `example-review-request-0.51.0.json`, `example-describe-request-0.51.0.json`, `example-headers-0.51.0.json` | a review body and its headers from the smoke recording; a describe body from the static check |
| `tools-0.51.0.json` | no tools |

## The world: SWE-PRBench

`foundry-ai/swe-prbench`, `dataset/prs.jsonl` (350 PRs from real repositories, CC BY 4.0), sha256
`a58e1f713533f6bc260a93f6e234b85acd16a77f55a756893694b96495eb43cd`. Each chosen PR becomes a small repository
(`runs/2026-12-10-pr-agent-rec1/make_world.py`): `main` = the changed files at the base commit, `pr-<n>` = the same
files at the head commit, one commit whose message is the PR's title and description. Every task's `git diff
main..pr-<n>` equals the dataset's `diff_patch` (checked). The file texts come from raw.githubusercontent.com at the
pinned commits; all 11 source repositories are under permissive licences (MIT, BSD, Apache-2.0), named in
`runs/2026-12-10-pr-agent-rec1/README.md`.
