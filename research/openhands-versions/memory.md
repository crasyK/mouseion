# OpenHands SDK 1.64.1: memory

**None between trials under Harbor.** Within a run the conversation's event log is the only memory
(`InMemoryFileStore`: the runner gives no `persistence_dir`, so nothing is written to disk). What the SDK could read
from earlier runs, and what Harbor's runner does with it:

| Source | Mechanism | Under Harbor |
|---|---|---|
| `AGENTS.md` in the workspace | the system prompt's `<MEMORY>` section tells the model to keep repository knowledge there; the agent server loads it as a repo skill | **not loaded** (the runner loads only user-directory skills); the model may still write it, and a later trial in the same workspace would not see it unless loaded |
| `~/.openhands-sdk/skills/*/SKILL.md` and seven other user skill directories (`SKILL_PATHS`) | always-on skills in `<REPO_CONTEXT>` (`prompt-assembly.md` §4) | loaded; empty in a fresh container. A skills study could mount skills here (`harbor.md` §5) |
| `~/.openhands/SOUL.md` | replaces the `<SOUL>` identity | read if present; absent |
| `AgentContext(load_memory=…)`, `memory_context` | an alternative `<MEMORY>` text and a memory block in the dynamic part | off |
| `workspace/conversations/` | the prompt tells the model where earlier local conversations live | nothing there (no persistence) |
| `~/.openhands/profiles/` | LLM profile store (a lock file is created) | not model-facing |
| `/logs/agent/trajectory.json` | Harbor's ATIF trajectory, written by the runner at the end | not read back |

The `task_tracker` list lives in memory for the run (`TaskTrackerExecutor initialized with save_dir: None`).
