# Prospero 0.24.0: the system prompt

One system message, built once per session (`engine.cpp` sessprefix around line 20600; `tools.cpp` systemprompt()):

1. **systemprompt()**: the role and working rules (fixed text), then `Working directory: <cwd>` and
   `Platform: POSIX (macOS or Linux)`.
2. **Temporary files:** the session's scratch directory `/tmp/prospero-<uid>/<session id>` (session id =
   `YYYYMMDD-HHMMSS-xxxx`).
3. **Skills:** only the built-in `prospero` skill (how to use and configure Prospero) unless skill folders exist.
4. **Instructions** (only when found): a fixed paragraph, then per file `\n\n## <path>\n\n<text>`. Files:
   `~/.config/prospero/AGENTS.md`, then AGENTS.md (or CLAUDE.md) from the root down to the cwd. The prompt names the
   user file's path whether it exists or not.
5. **Memory:** the project's memory directory `~/.local/state/prospero/memory/<cwd with / → ->` (e.g. `-app`) and
   its index MEMORY.md, `(empty: no memories yet)` for a fresh state directory (every trial).

Host values in the rebuild (`harness.yaml`): `${CWD}`, `${SCRATCH}`, `${MEMDIR}`, `${HOME}`, `${INSTRUCTIONS}`
(the files' text, a line block `${if INSTRUCTIONS}` … `${end}` that also drops the blank line after it). Everything
else is Prospero's bytes (`checks/build_yaml.py` writes harness.yaml from the two prompt files here; `--check`
compares). The prompt is 3465 bytes in `/work` without instructions. The user message is the task as given.
