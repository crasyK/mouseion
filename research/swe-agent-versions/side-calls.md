# SWE-agent: side calls

**To the model endpoint: none.** Every request is a main `POST /chat/completions` (one per step, re-ask or retry,
`request-assembly.md`). No title, summary, probe, `/models` lookup or token-count request; no request after the last
reply (the final `submit`'s output ends the run without a further call). Checked: all captured exchanges, across
seven scenarios, are chat completions to `api_base`.

**Elsewhere (not part of the endpoint's wire, but in the trial):**

| What | When, from where | Note |
|---|---|---|
| LiteLLM's model-cost map (GET raw.githubusercontent.com) | at `import litellm`, in the `sweagent` process | Harbor doesn't set `LITELLM_LOCAL_MODEL_COST_MAP`; whichever map loads, `openai/kit.glm-5.3-flash` isn't in it (the cost blocker, `harbor.md` §4a). The drivers set it and strace saw no connect at all |
| `git clone`/`fetch` of SWE-agent from GitHub, uv, Python 3.12, PyPI | Harbor's install | |
| `git fetch` in the task's repository | SWE-agent's reset, before the first request | needs a remote to do anything; a no-op without one |
| `pip install 'tree-sitter==0.21.3'`, `tree-sitter-languages` | `edit_anthropic/install.sh`, in the agent's shell before the first request | goes to whichever `pip` the shell finds (the uv venv has none; the image's may install into the task's Python); failures ignored. Without `tree_sitter_languages` the filemap view falls back to plain output |
| `git rev-parse` in SWE-agent's and SWE-ReX's package directories | `get_agent_commit_hash`, `get_rex_commit_hash` | local subprocesses, for the trajectory's info |

No telemetry or update check in SWE-agent or SWE-ReX's local deployment.
