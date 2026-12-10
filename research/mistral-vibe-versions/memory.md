# Mistral Vibe 3.1.5: memory

**Across runs: none under Harbor.** Each trial has a fresh `VIBE_HOME` (`/logs/agent/vibe-home`) and starts a new
session; `--resume`/`--continue` are not passed.

What a run reads into the prompt: `AGENTS.md` (the project's, in and above the working directory, if trusted; a
user-level one in `$VIBE_HOME`), the git snapshot (`prompt-assembly.md`).

Within a run, outside the messages:
- `unified_harness_scratchpad`: a per-session directory the model writes notes to ("Files kept here outlive the
  messages that produced them: after the conversation is summarised, list and read them back"), the only memory that
  survives compaction besides the summary;
- `todo`: a per-session list (also `tools.vibe.todo`);
- saved large outputs (`tool-results.md`);
- the session journal under `$VIBE_HOME/logs/session/unified/<id>/` (`journal/*.jsonl`, `chunks/`, `generations/`,
  `meta.json`), which `--resume` would reload; written for people and resumption, not shown to the model.
