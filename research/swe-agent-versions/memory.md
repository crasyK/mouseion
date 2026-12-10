# SWE-agent: memory

**None the model sees.** Nothing persists between runs that feeds a later prompt: no notes file, no project
instructions (no `AGENTS.md`/`CLAUDE.md` reading), no session resume in `sweagent run`. Each Harbor trial starts from
default.yaml in a fresh container.

Within a run, state lives outside the messages: the registry file `/root/.swe-agent-env` (the review stage of
`submit`, `str_replace_editor`'s undo history), `/root/state.json` (the working directory), `/root/model.patch`. Only
their effects reach the model, as tool output.

Written for people, not the model: the trajectory (`.traj`: every step's full `query`, the history, info),
`<id>.{trace,debug,info}.log`, `preds.json`, read by Harbor after the run.
