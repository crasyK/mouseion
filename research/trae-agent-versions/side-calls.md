# Trae Agent (e839e55): side calls

**None under Harbor's config.** Every request is a step of the one agent: no title, no probe, no model list, no
summary, nothing after the last reply (the process writes the trajectory and the patch file and exits). Retries
re-send the step's request (Trae's `retry_with` up to `max_retries`, the SDK's own retries inside; `request-assembly.md`
§4).

**Lakeview** (off: Harbor writes `enable_lakeview: false`): when on, the console summarises each step with a second
`LLMClient` on the `lakeview` model config, two non-history calls per step (`extract_task_in_step`,
`extract_tag_in_step`, `reuse_history=False`), from the console task while the agent runs.

**MCP** (none configured): would start the configured servers and add their tools.

**Network elsewhere:** none from Trae itself (every jail log empty). Harbor's install fetches uv
(`astral.sh/uv/install.sh`, if missing), a managed Python 3.12 and the packages from PyPI and the git repository.

**Local writes:** the trajectory JSON (`--trajectory-file`, rewritten after every step, with every request's
`input_messages` and every response), the patch file (`git diff` of the working directory at the end; empty when
`/app` isn't a repository), `~/.trae-agent/` (CKG databases older than a week are deleted at start; the CKG tool is
not in Harbor's list).
