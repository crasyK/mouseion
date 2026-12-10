# Kimi Code 2.2.0: memory

**Kimi Code 2.2.0 has no memory between runs that reaches the model on its own.** No memory tool, no memory files in
the prompt, no extraction or recall (the board's settings note agrees: "no memory").

What persists, and where it could enter the bytes:

| Store | Path (Harbor: `KIMI_CODE_HOME=/logs/agent/.kimi-code`) | Reaches the model? |
|---|---|---|
| Sessions: `wire.jsonl` per agent (every message, loop event, request record), `state.json`, file history | `${KIMI_CODE_HOME}/sessions/wd_<cwd name>_<hash>/session_<id>/…` | only on `--continue`/resume (Harbor's `resume`), or by the model reading it after a compaction (the recovery footer points there) |
| `config.toml` (thinking, model, hooks) | `${KIMI_CODE_HOME}/config.toml` | through `reasoning_effort` |
| `AGENTS.md` | `${KIMI_CODE_HOME}/AGENTS.md`, `~/.agents/AGENTS.md`, project files | yes, in the system prompt, if present |
| Skills | `--skills-dir`, user/project skill dirs | the skills list |
| Todo list, goals, cron | in-session state | through their tools |

Within a run, "context memory" (`agent/contextMemory`) is the conversation itself plus compaction.

**Carrying anything between trials** would mean writing an `AGENTS.md` into `${KIMI_CODE_HOME}` or carrying sessions
for `--continue`; neither is part of the harness as shipped. Harbor writes `KIMI_CODE_HOME` under `/logs/agent`, so
the whole home (sessions included) already lands in the trial's logs.
