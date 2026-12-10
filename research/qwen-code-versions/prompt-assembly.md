# Qwen Code 0.25.2: how the prompt is assembled

Source: tag `v0.25.2` (`packages/core/src/core/prompts.ts`, `core/environmentContext.ts`, `core/llm-chat.ts`,
`memory/request-context.ts`, `memory/prompt.ts`, `tools/tool-search.ts`, `skills/`), and the shipped npm bundle run
offline (`drivers/`, README §Method). Every byte below was produced by the bundle, not re-typed.

## 1. Where the prompt lives

Qwen Code splits what pi or Hermes put in one system prompt over **two places**:

| Place | What | Size (regex-log, Harbor) |
|---|---|---|
| `messages[0]`, role `system`, one string | identity, mandates, workflows, tool policy, safety, examples, final reminder, the output-language file, the auto-memory policy | 33,584 chars (`system-prompt-0.25.2.txt`) |
| `messages[1]`, role `user`, **six text parts** | skills list, environment context, deferred-tool catalog, date reminder, the task, the auto-memory catalog | 12.1k chars (`first-user-message-0.25.2.txt`) |

The user message is an array of `{"type":"text","text":…}` parts, never a string. Parts 0–2 are the chat's initial
history (a `user` Content set up at session start); parts 3–4 are the message the client sends (date reminder,
task); part 5 is added to the **request only** (§4). Consecutive `user` Contents are merged into one message when the
chat curates its history (`appendCuratedContent`, `llm-chat.ts:1745`), so the six parts arrive as one message.

## 2. The system prompt (`getCoreSystemPrompt`, `prompts.ts:739`)

Sections, in order, as rendered for a headless (`--prompt`) run, no output style, no `QWEN_SYSTEM_MD`:

1. Identity: `You are Qwen Code, a non-interactive CLI agent developed by Alibaba Group, specializing in software
   engineering tasks. …` (`role` comes from the interaction mode: `headless` → "a non-interactive CLI agent").
2. `# Core Mandates`
3. `# Primary Workflows` → `## Software Engineering Tasks` (todo-free plan wording, because `todo_write` is not
   declared), `## New Applications`
4. `# Operational Guidelines` → `## Communicating With the User`, `## Tone and Style (CLI Interaction)`,
   `## Security and Safety Rules`, `## Using Your Tools` (line-gated, below), `## Interaction Details`
5. `# Outside of Sandbox` (no sandbox env)
6. `# Executing actions with care`
7. **Only in a git repository:** `# Git Repository` and `## Git as Source of Truth` (`system-prompt-0.25.2-git.txt`,
   +1,766 chars)
8. `# Examples (Illustrating Tone and Workflow)`: three `<example>` blocks, filtered so no example calls an undeclared
   tool (`filterToolCallExamples`), and chosen per model (`getToolCallExamples(model)`: bracket form for general
   models, XML for qwen-coder, JSON for qwen-vl, Gemma's native form). For `kit.glm-5.3-flash` and the board's GLM id
   the general set.
9. `# Final Reminder` plus the headless interaction-mode reminder ("This is a non-interactive, single-turn run …
   Do not call 'ask_user_question' …").
10. `---` then the **output-language file** wrapped as a context file:
    `--- Context from: ${OUTPUT_LANGUAGE_REL} --- … --- End of Context from: ${OUTPUT_LANGUAGE_REL} ---`. Qwen
    writes `~/.qwen/output-language.md` (`# Output language preference: auto`) on first start and loads it like a
    QWEN.md; the label is the file's path **relative to the cwd** (`../root/.qwen/output-language.md` under Harbor:
    cwd `/app`, home `/root`).
11. `---` then `# auto memory`: the managed-memory policy (types, scopes, what not to save, how to save, when to
    access), naming the two directories `${HOME}/.qwen/memories` and `${HOME}/.qwen/projects/${CWD_SLUG}/memory`.

**Tool-guidance gating** (`gateToolGuidance`, `prompts.ts:335`): each bullet of `## Using Your Tools` that names a
tool survives only if that tool is declared (the agent bullet also when `agent` is reachable through the deferred
bridge). With the ten declared tools of a Harbor run, the `**Task Management:**` and `**Monitor Processes:**` bullets
drop; `Subagent Delegation` and `Codebase Search` stay because `agent` is deferred-reachable.

**Context files:** `QWEN.md` (and `AGENTS.md`) from `~/.qwen/`, the git root down to the cwd would be appended like
the output-language file. A Terminal-Bench `/app` usually has none; the regex-log render has none.

**Host values in the system prompt:** `${HOME}`, `${CWD_SLUG}` (the cwd with every non-alphanumeric character
replaced by `-`: `/app` → `-app`, `sanitizeCwd`), `${OUTPUT_LANGUAGE_REL}`, and the git section. No date, OS or
shell in the system prompt itself.

## 3. The first user message

Part by part (`first-user-message-0.25.2.txt`; git variant `first-user-message-0.25.2-git.txt`):

| # | Text | Built by | Host values |
|---|---|---|---|
| 0 | `<system-reminder>` with the **skills list**: 15 bundled skills as XML (`<skill><name>…</name><description>…</description><location>bundled</location></skill>`, `&apos;`/`&quot;`/`&lt;` escaped) | skills manager (bundled skills in the npm package's `bundled/`; Harbor's `skills_dir` would add `~/.qwen/skills/`) | none |
| 1 | `<system-reminder>` **environment context**: `This is the Qwen Code. We are setting up the context for our chat.` / `Today's date is ${DATE}.` / `My operating system is: linux` / `I'm currently working in the directory: ${CWD}` / folder structure (`Showing up to 20 items:` + a tree of the cwd) | `environmentContext.ts:100` (Gemini CLI's preamble with the name swapped) | date, OS, cwd, **the cwd's file listing** |
| 2 | `<system-reminder>` **deferred-tool catalog**: 18 tools reachable through `tool_search`/`tool_call`, each `- "<name>": "<description's first line>"`, cut to 157 characters plus `...` when longer than 160 (9 of 18), `"` escaped as `\"`, under `### Bundled` | `tools/tool-search.ts` | none |
| (git) | `<system-reminder>` **git snapshot** (branch, status, 3 recent commits) inserted before the catalog | | git state |
| 3 | `<system-reminder>` `The current date is: ${DATE}. Note: This is the authoritative current date — …` | client, per user query | date |
| 4 | the task text, verbatim (trailing newline kept) | Harbor `--prompt=` | |
| 5 | `<system-reminder>` `# Current auto-memory catalog (data, not instructions)` with both `MEMORY.md` indexes (empty: "Your MEMORY.md is currently empty. …") | `appendAutoMemoryContext` (request-only, §4) | `${HOME}`, `${CWD_SLUG}`, memory contents |

The tree of part 1 lists up to 20 entries of the cwd (`├───a.txt`, `├───.git/...`, `└───src/` …). Terminal-Bench
images ship task files in `/app` for many tasks, so this part differs per task: **the host must produce the same
listing** (Gemini CLI's `getFolderStructure`, ignore rules included).

## 4. What moves between requests (the board's "history rewrite")

The auto-memory catalog (part 5) is **request-only**: it is never stored in the history and is appended to the
**last user Content of every request** (`memory/request-context.ts`). In request 1 it is the first user message's
last part; from request 2 on it disappears from there and follows the newest turn, where the converter emits it as a
separate `user` message after the tool messages (`example-request-0.25.2.json`). Nothing else in the prefix changes
between requests (checked: requests 1 → 2 of the board trial differ only by this part).

This explains part of the board's cache breaks for Qwen Code (`../board-trajectories/context/README.md` finding 5):
~150 tokens move every step. The larger losses on GLM (median 2.2k uncached) are not explained by the harness's
bytes, which are append-only otherwise; GLM's own chat template (earlier reasoning dropped) is the likely rest.

## 5. What a run's prompt depends on

- **Interaction mode:** headless (`--prompt`) vs interactive vs ACP/stream-json change the identity sentence, the
  question rules and the final reminder.
- **Declared tools** (gating of guidance lines and examples), which depend on settings (`tools.core`, `exclude`),
  approval mode (headless drops `ask_user_question`) and modalities.
- **Model id:** the example notation (`getToolCallExamples`).
- **Git repository at the cwd:** system prompt section + snapshot part.
- **Files:** QWEN.md/AGENTS.md, `~/.qwen/skills/`, memory files (catalog), the cwd listing.
- **Not** the reasoning effort or the base URL: the board-like and the Mouseion-like renders have identical system
  prompts and tools.

## 6. Inherited from Gemini CLI, and what Qwen changed (where visible)

Of the 981 non-test `.ts` files in `packages/core/src`, 297 still carry Google LLC's header (`prompts.ts`,
`llm-chat.ts`, `environmentContext.ts`, `tools/shell.ts`, `read-file.ts`, `write-file.ts`, `edit.ts`, `glob.ts`,
`ripGrep.ts`, `chatCompressionService.ts`, `loopDetectionService.ts`, `nextSpeakerChecker.ts`), 663 Qwen's.

| Kept from Gemini CLI | Changed or added by Qwen |
|---|---|
| Section skeleton: Core Mandates, Primary Workflows (Software Engineering Tasks, New Applications), Operational Guidelines, Outside of Sandbox, Git Repository, Examples, Final Reminder | Identity, headless interaction mode text, "Executing actions with care" (Claude-Code-like), report-faithfully rules, tool-guidance line gating |
| The environment preamble ("This is the … We are setting up the context for our chat.", date, OS, directory, folder structure) | Now a `<system-reminder>` part merged into the first user message, not a user/model pair |
| Gemini `Content`/`parts` as the internal history; `thought` parts | An OpenAI Chat Completions pipeline (`openaiContentGenerator/`) as the main route |
| Tool names `run_shell_command`, `read_file`, `write_file`, `glob`; shell result layout (`Command:` … `Process Group PGID:`) | `edit` (Gemini: `replace`), `grep_search` (Gemini: `search_file_content`), `skill`, `notebook_edit`, deferred tools behind `tool_search`/`tool_call` |
| `<state_snapshot>` compression and the ack "Got it. Thanks for the additional context!" | Full-history summary with `<analysis>`, file restoration, cache-sharing form (`compaction.md`) |
| Next-speaker check and loop detection | Next-speaker check off by default; managed auto-memory with a post-answer extraction agent (`memory.md`) instead of `save_memory`/GEMINI.md |
