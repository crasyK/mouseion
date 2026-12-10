# browser-use 1.0.12: memory

No memory between runs in the recorded setup: each trial is a fresh container, a fresh `Agent`, a fresh Chromium
profile and an empty workspace.

What persists, and where it could matter:

| Scope | What | Reaches the model |
|---|---|---|
| within a run | REPL variables, imports, functions (the worker process); lost on a worker restart (`RESTARTED` text) | through the model's own code's output |
| within a run | files in the workspace (`/out/workspace`), the cell output files (`.browser-use/cells/`), compaction archives (`.browser-use/context/`) | through the model's code; the checkpoint names the archive's path |
| within a run | the browser's tabs, cookies, storage (the daemon and Chromium outlive a worker restart) | through page reads |
| across runs of one `Agent` | `agent.add_new_task(task)` then `run()` continues the conversation (the previous history and its compaction state); a plain second `run()` starts fresh | the earlier history in the requests; not used here (one run per Agent) |
| across runs on one machine | browser-harness's agent workspace (`agent_helpers.py`, domain skills): browser-use points it at `<state>/agent-workspace` per run, never the user's global one | no |
| across runs on one machine | a `Browser('chrome')` profile copy, the cloud profile (`cloud_profile_id`) | page state; not used here (`Browser('chromium')`: a fresh profile) |

No notes, no skills learned, no vector store, no user profile. The judge's `gotchas` are returned to the caller
(and, with telemetry on, reported); they never reach a later run's prompt.
