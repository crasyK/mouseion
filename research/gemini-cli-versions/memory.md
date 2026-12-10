# Gemini CLI 0.71.1: memory

Source: tag `v0.71.1`, `packages/core/src/config/memory.ts`, `services/memoryService.ts`, `prompts/snippets.ts`
(`renderUserMemory`, memory routing rules), `utils/environmentContext.ts`, `tools/jit-context.ts`,
`cli/src/utils/autoMemory.ts`.

## 1. Memory files (read at start)

| Tier | File | Where it goes |
|---|---|---|
| global | `~/.gemini/GEMINI.md` | system instruction, `<global_context>` |
| private project memory | `~/.gemini/tmp/<slug>/memory/MEMORY.md` | system instruction, `<user_project_memory>` |
| extension + project | extension context files, the workspace's `GEMINI.md` | first user message, inside `<session_context>` |
| subdirectory | `GEMINI.md` below the workspace root | appended to `read_file` / `write_file` / `replace` results when the tool touches that directory (JIT) |

In a fresh Harbor trial none exist (a Terminal-Bench `/app` normally has no `GEMINI.md`), so nothing is added; the
system instruction still describes the tiers and names the two private paths (`prompt-assembly.md` §2). There is no
`save_memory` tool: the model is told to edit the files with `write_file`/`replace`.

## 2. Between turns and runs

- **No memory between turns** beyond the chat history itself.
- **Auto-memory** (`memoryService.ts`, "skill extraction" from past sessions into `~/.gemini/tmp/<slug>/memory/skills`):
  started only from ACP sessions (`startAutoMemoryIfEnabled`), not headless; off unless enabled.
- **Session files:** every run writes `~/.gemini/tmp/<slug>/chats/session-<time>-<id>.jsonl` (Harbor copies the newest to
  `gemini-cli.trajectory.jsonl`). A later run reads them only with `--resume`. Harbor's containers are fresh per trial, so
  nothing carries over.
- **Topic state** (`update_topic`) lives in memory for the run; it reaches the prompt only when the system instruction is
  rebuilt (`[Active Topic: …]`).

## 3. For the rebuild

Nothing to carry: the memory paths are host values in the prompt text, and JIT context would be part of the recorded
tool results.
