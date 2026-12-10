# Kilo CLI 7.8.32: how the prompt is built

Captured from Kilo's own `kilo run` offline (`README.md`, scenarios `Fks1`, `Fks2-git`) and read in source. Paths under
`packages/opencode/src/`. The rendered template is `system-prompt-7.8.32.txt` (13,674 characters with placeholders;
13,771 in the `Fks1` render). Diff columns as in `README.md`: OpenCode 2.2.7 (rebuilt) / OpenCode 1.18.26 (parent).

## The system message

One `system` message. `LLMRequestPrep.prepare` (`session/llm/request.ts:70-90`) joins, with `"\n"`:

| # | Part | Source | Varies with | vs parent |
|---|---|---|---|---|
| 1 | **Soul**: `You are Kilo, a highly skilled software engineer…` with `# Personality` and `# Code` (1,606 chars) | `kilocode/soul.txt`, `SystemPrompt.soul()` | — (left out for the `title` and `branch-name` agents and for OpenAI OAuth) | Kilo only |
| 2 | Provider prompt: for GLM `session/prompt/default.txt` (OpenCode's `default.txt` rebranded: `You are Kilo, an interactive CLI tool…`, `/help`, issues URL `github.com/Kilo-Org/kilocode`, docs `kilo.ai/docs`) | `SystemPrompt.provider(model)`: `anthropic`/`beast`/`codex`/`gemini`/`gpt`/`gpt55`/`kimi`/`ling`/`meta`/`trinity`/default by model id; `model.prompt` override | the model id (`glm` → default) | 1.x: same selection, OpenCode text; 2.x: one agent prompt with tool guidance |
| 3 | Environment (`KilocodeSystemPrompt.environment`): `You are powered by the model named ${MODEL_ID}. The exact model ID is ${PROVIDER_ID}/${MODEL_ID}`, `Here is some useful information…`, `<env>` with `Is directory a git repo`, `Platform`, `Today's date` (`Date.toDateString()`), **`Project config: .kilo/command/*.md, …`**, **`Global config: ${XDG_CONFIG_HOME}/kilo/ (same structure)`**, optional `Default shell` (editor only), `</env>` | `kilocode/system-prompt.ts` | model, git, date, config dir | 1.x has the env block with `Working directory`/`Workspace root folder` lines **in the system prompt**; Kilo moved those to the user message (below) |
| 3b | Project references (`<available_references>`) | config `references` | none configured | Kilo only |
| 4 | Memory blocks (guidance + saved blocks) | `KilocodeSystemPrompt.memoryBlocks`, only when Kilo Memory is enabled | off by default (`memory.md`) | Kilo only |
| 5 | **Board instructions**: `You share a persistent board with the main agent and its task children.` … (13 lines) | `kilocode/board/context.ts` `BoardContext.instructions`, when the `board_read` tool is offered and the board is allowed for the session | present in a `kilo run` session | Kilo only |
| 6 | Instructions: `Instructions from: <absolute path>\n<file content>` per file | `session/instruction.ts`: global `AGENTS.md` (config dir), `~/.claude/CLAUDE.md`, then the first project match walking up from cwd: `AGENTS.md`, `CLAUDE.md`, `CONTEXT.md` | **a task image with AGENTS.md/CLAUDE.md** (scenario `Fks2-git`) | = 1.x |
| 7 | MCP instructions (`<mcp_instructions>`) | `SystemPrompt.mcp` | none configured | = 1.x |
| 8 | Skills: `Skills provide specialized instructions…`, `Use the skill tool…`, `<available_skills>` with the built-in **`kilo-config`** (`<location>builtin</location>`) | `SystemPrompt.skills` | skills in `~/.kilo`, `.kilo/`, `~/.claude`, `~/.agents` and config | 1.x lists skills too (none built in) |
| — | `json_schema` output: the structured-output instruction | `STRUCTURED_OUTPUT_SYSTEM_PROMPT` | not in `kilo run` | = 1.x |

Order in the code: soul, provider prompt, then `input.system` = environment, memory, board, instructions, MCP, skills
(`session/prompt.ts:1849-1857`), then the user message's own `system` (none). A plugin hook
(`experimental.chat.system.transform`) may rewrite the list; none is installed.

## The user message (Kilo's change)

`kilo run` sends the task **unquoted** (`buildRunMessage`; OpenCode 1.x wraps an argument containing a space in
double quotes and escapes inner quotes: `"Count the lines…"`). Before each request
`KiloSessionPrompt.injectEditorContext` (`kilocode/session/prompt.ts:462-505`) appends to **every user message** a
synthetic text part built by `environmentDetails` (`kilocode/editor-context.ts`):

```
\n\n<environment_details>\nMessage time: <message creation time, ISO UTC to the second>\nWorking directory: <cwd>\nWorkspace root folder: <worktree>\n</environment_details>
```

- The time is the user message's own creation time (cached per message), so earlier user messages keep theirs.
- `Workspace root folder` is the git worktree root, or **`/`** outside git (OpenCode 1.x's worktree for a non-VCS
  directory). Our wrapper can set `KILO_FAKE_VCS=git` (Harbor does `OPENCODE_FAKE_VCS=git` for OpenCode); it was not
  set in the captures (open point in `harbor.md`).
- Editor fields (`Active file`, `Visible files`, `Open tabs`) only come from the IDE extensions.
- The part is synthetic: not stored, re-added on every request. With text parts only, the AI SDK sends the user
  `content` as an **array of `{"type":"text","text":…}`** (a single part would still be an array; OpenCode 1.x sends a
  plain string because it has one part).

## Host values

| Placeholder / value | Where | In a Harbor run | How a rebuild gets it |
|---|---|---|---|
| `${MODEL_ID}`, `${PROVIDER_ID}` | system | `kit.glm-5.3-flash`, `kit` | replay: recorded prompt; live: flags |
| `${GIT}` | system | `no` in a plain `/app`, `yes` in a repo | replay: recorded |
| `${DATE}` | system | `Thu Nov 26 2026` (container time zone) | replay: recorded |
| `${XDG_CONFIG_HOME}` | system (`Global config:`) | the wrapper's config dir (e.g. `/root/.config`) | replay: recorded |
| message time, cwd, worktree | user (`<environment_details>`) | `2026-11-26T…Z`, `/app`, `/` (or the repo root) | replay: recorded per message |
| AGENTS.md / CLAUDE.md content | system | the task image's | replay: recorded |

## Mid-run changes

The system prompt is rebuilt before every step (date, AGENTS.md, skills may change). Kilo adds user-side
`<system-reminder>` parts in some cases: the **agent switch** after a compaction (`The active agent has changed from
compaction to code. …`, `kilocode/session/agent-switch.txt`), plan-mode and mode reminders (`kilocode/session/
mode-reminders.ts`, not in `code`), the continuation context after `--continue`. `MAX_STEPS_PROMPT` is sent as a user
message on the last step (Kilo's change: 1.x sent an assistant prefill); the `code` agent has no step limit.

## Checked

`Fks1` (plain dir) and `Fks2-git` (git repo with AGENTS.md) differ exactly in `${GIT}`, the config path, the
`Instructions from:` block and the user message's worktree line. The agent is `code` (Kilo's default primary agent;
OpenCode's is `build`).
