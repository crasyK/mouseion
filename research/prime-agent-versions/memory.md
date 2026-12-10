# Prime Agent 0.10.5: memory between turns and runs

**The continual harness.** Prime Agent keeps "supplemental harness state" — prompt notes, memories, skill
descriptions, subagent specs, factory entries — that `/refine` (manual, model-requested via `await refine.run()`, or
automatic after a compaction, `side-calls.md`) edits with small Create/Update/Delete edits. Two scopes
(`CHANGELOG` 0.10.5):

| Scope | Store | Read by |
|---|---|---|
| local (default) | the session's artifact directory (`harness/harness_state.json` under the session dir) | this session's digest |
| global | `~/.prime/agent/harness/harness_state.json` (+ refinement history) | every new session's digest |

The model sees it as the **harness digest**, a user message before the task (`first-messages-0.10.5.txt`): on a fresh
home "No saved harness entries yet." with zero counts. A resumed session appends an updated digest only when the
durable state changed. The base system prompt is never rewritten.

**In a Terminal-Bench run:** each trial starts from a fresh container home, so the digest is the empty one, and any
refinement happens after the final answer (nothing reads it). Memory therefore does not change the requests of a
single trial, unless the wrapper reuses a home across trials (it must not).

Other state:

- Sessions: `~/.prime/agent/sessions/<session id>.jsonl` (the path is in the system prompt); `--session-dir`,
  `PRIME_AGENT_SESSION_DIR`, `--no-session`.
- The Python kernel's variables persist across cells within a run (and are revived best-effort on resume).
- `telemetry.json` holds an installation id (not sent to the model).
- Global user files that would change the prompt if present: `~/.prime/agent/settings.json`, `model-prompts.toml`,
  user skills (`~/.prime/agent/skills`), `AGENTS.md` up the tree. A fresh container has none.
