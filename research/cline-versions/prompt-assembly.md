# Cline CLI 3.0.75: how the prompt is assembled

Source: tag `cli-v3.0.75`, `apps/cli/src/runtime/prompt.ts` (`resolveSystemPrompt`, `buildUserInputMessage`),
`sdk/packages/shared/src/prompt/cline.ts` (`buildClineSystemPrompt`), `shared/src/prompt/system/yolo.ts` and `act.ts`
(templates), `core` rules merging (`mergeRulesForSystemPrompt`, user-instruction service), `agents/src/agent-runtime.ts`
(completion reminder). Every byte in the `.txt` files is the binary's own output (README §Method).

## 1. Where the prompt lives

| Place | What | Size (regex-log, empty `/app`) |
|---|---|---|
| `messages[0]`, `system`, a string | the **yolo** template with `<env>` filled in, rules appended | 4,503 chars with placeholders (`system-prompt-3.0.75.txt`) |
| `messages[1]`, `user`, a string | the task, verbatim (Harbor strips surrounding whitespace) | 1,020 chars |
| `messages[2]`, `user`, a string | `[SYSTEM] This run is not complete until you call one of these terminal completion tools: submit_and_exit. Continue working if requirements are not met. If the task is complete, call the appropriate terminal completion tool now.` | 227 chars |

User messages are plain strings on the wire when they hold one text part (`@ai-sdk/openai-compatible` collapses a
single text part); the two user messages are **not** merged.

## 2. The system prompt

`--yolo` sets mode `yolo` → template `CLINE_SYSTEM_PROMPT_YOLO_MODE` (`act` mode would use a different template and
the `<user_input mode=…>` explanation; plan mode adds plan rules). The template, in order: identity (`You are Cline, a
careful and helpful coding agent that works in the background. You are tasked to solve an issue reported by the user who
you cannot communicate with directly. …`), `RULES:` (13 bullets: output format, libraries, complete code, plan in one
paragraph, proactive, failed fixes, payloads in tool arguments, text responses, task notes, absolute paths,
parallel tool calls incl. a mention of `search_codebase` (not declared in yolo), verification), `Environment you are
running in:` `<env>` block, `IMPORTANT:` (fix the bug, verify by execution, submit with `submit_and_exit` and
`verified`), then `{{CLINE_RULES}}` and `{{CLINE_METADATA}}`; the result is `.trim()`-ed.

| Placeholder | Value | Host value |
|---|---|---|
| `{{PLATFORM_NAME}}` | `process.platform` → `linux` | |
| `{{CURRENT_DATE}}` | `new Date().toLocaleDateString()` → `11/26/2026` in the binary's (en-US) locale | date |
| `{{IDE_NAME}}` | `Terminal Shell` | |
| `{{CWD}}` | the working directory (`/app`) | cwd |
| `{{CLINE_RULES}}` | the workspace and global rules, `# Rules\n## Workspace AGENTS.md\n<content>` (captured with `AGENTS.md` = `Use tabs.`: `system-prompt-3.0.75-agents-md.txt`); `.clinerules` files and global rules in `~/.cline` go here too; empty → nothing (the trim removes the trailing blank lines) | rules files |
| `{{CLINE_METADATA}}` | workspace metadata JSON, **only for the `cline` provider**; empty for `openai-compatible` (a git repo adds nothing, checked) | |

`--system <text>` would replace the whole prompt; not used by Harbor.

## 3. The user messages

- **The task:** `buildUserInputMessage` resolves slash commands (`/skill …` expanded in yolo, where the skills tool is
  absent) and **file mentions** `@/path`, `@~/path`, `@./path` (`@"…"` quoted form): the files are read and attached as
  file parts. Terminal-Bench tasks rarely contain such tokens; a task that did would change the first user message.
  The session file stores the message wrapped as `<user_input mode="yolo">…</user_input>`; the request carries the
  plain text (checked).
- **The completion reminder** (`AgentRuntime.getCompletionToolReminderMessage`): added because yolo requires a
  completion tool (`completionPolicy.requireCompletionTool`), once at the start of the run and **again after every
  assistant reply without tool calls** (then the loop continues). The tool list in the text is sorted
  (`submit_and_exit` only).

## 4. What moves between requests

Nothing in the prefix: the system prompt is built once per run; history is append-only until a compaction
(`compaction.md`). Messages appended mid-run besides tool results: the completion reminder (text-only replies), the
max-tokens nudge (`Your previous response was cut off because it reached the model's output-token limit before
finishing. …`, at most 3 times in a row), the loop warning (`Detected 3 consecutive identical calls to \`<tool>\`;
consider trying a different approach.`), and recovery notices from the mistake tracker.

## 5. What a run's prompt depends on

- **Mode:** `--yolo` (Harbor) → yolo template and the yolo tool preset (4 tools); without it `act` (more tools:
  search, web fetch, skills, ask-question, spawn, teams).
- **Files:** rules (`AGENTS.md`, `.clinerules`), file mentions in the task.
- **Provider id:** `cline` would add workspace metadata; `openai-compatible` adds nothing.
- **Not** the effort or the base URL.
