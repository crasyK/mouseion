# omp 19.2.1: memory between turns and runs

**None in a default headless run.** Every memory system omp has is off by default (`drivers/omp-config-defaults-19.2.1.json`):

| System | Setting (default) | What it would do |
|---|---|---|
| Memories (rollout summaries) | `memories.enabled: false` | summarise past sessions in two stages (`memory-extraction-system.md`, `memory-consolidation-system.md`) and inject up to 5,000 tokens |
| Memory backends | `memory.backend: "off"` | `hindsight` (an HTTP service, default `http://localhost:8888`) or `mnemopi` (local DB + embeddings): auto-recall per turn, auto-retain every N turns; `memory_recall`/`retain`/`reflect` tools |
| Autolearn | `autolearn.enabled: false` | propose skills after ≥ 5 tool calls |
| Advisor | `advisor.enabled: false` | a second model reviews each turn and injects notes |
| Checkpoints | `checkpoint.enabled: false` | |

What does persist, none of which reaches the model in a fresh run:

- The session file (`~/.omp/agent/sessions/<cwd with / as ->/<ISO time>_<session id>.jsonl`, or `--session-dir`), title/card usage records (`model_usage` entries), the
  artifact store (`local://N.log` spills), a usage journal. A new `omp -p` run starts a new session; `--continue` /
  `--resume` are not used.
- The install id in `~/.omp` keys **prompt perturbation**, which is off (`prompt-assembly.md` §Not in the prompt).
- Context files (`AGENTS.md`, `CLAUDE.md`, …) and skills found in the cwd and `~/.omp` are read at start
  (`prompt-assembly.md`); a fresh Terminal-Bench container has none unless the task ships them.

Within a run: the todo list (`todo` tool state) drives reminders (`side-calls.md` §3); the in-process bash keeps
shell state between calls (`tool-results.md`); per-turn pruning rewrites earlier `read` results (`compaction.md`).
