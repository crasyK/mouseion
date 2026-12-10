# OpenCode 2.2.7: how the system prompt is built

Captured from OpenCode's own request path (`README.md`, driver scenarios s1 and s3-git) and read in source. Paths under
`packages/core/src/`. The rendered template is `system-prompt-2.2.7.txt` (8,588 characters with placeholders; 8,781
in the s1 render).

## The parts

`SessionModelRequest.baseTranscript` (`session/model-request.ts:105-128`) gives the request two system parts; the
`context` hook of the identity plugin inserts a third between them (`plugin/identity.ts:20-30`). The Chat lowering joins
system parts with `"\n"` (`ai/src/protocols/shared.ts:213` `joinText`) into one `system` message.

| # | Part | Source | Varies with |
|---|---|---|---|
| 1 | The agent prompt: `session/runner/prompt/system.txt` with `${OPENCODE_TOOL_GUIDANCE}` replaced (`session/system-prompt.ts`): two lines if the tools include `shell`, one for `write`, one for `edit`, joined by `"\n"` | the `build` agent has no prompt of its own | the tool set (here all three) |
| 2 | `# Your Model` / `- Name: <model name>` / `- Provider ID: <provider>` / `- Model ID: <model id>` | `plugin/identity.ts:10-17` | the model; a config-registered model's name is its id |
| 3 | The instructions, rendered list joined by `"\n\n"` (`instructions/index.ts:270`), in this order (`session/context.ts:160-170`, "most to least shared across sessions"): | | |
| 3a | Code Mode: header and the `opencode` namespace's 8 tools as TypeScript-like signatures | `CodeModeInstructions`, `tool/plugin/opencode.ts` | MCP servers (none), version (order changed in 2.2.7) |
| 3b | MCP instructions, references | none configured | |
| 3c | Skills: the skill tool's preamble and `<available_skills>` with `opencode` and `report` | `skill/instructions` | skills in `~/.claude`, `~/.agents`, `~/.opencode`, the project's `.claude/.agents/.opencode` dirs and config; none in a task image |
| 3d | Instruction discovery: AGENTS.md (global config dir, then cwd up to the root; never CLAUDE.md) | `instruction-discovery.ts` | **a task image with an AGENTS.md** (not in this template) |
| 3e | `Today's date: <Date.toDateString()>` | `instructions/builtins.ts` `core/date` | the day, in the container's time zone |
| 3f | `Here is some useful information about the environment you are running in:` + `<env>` with working directory, workspace root folder, `Is directory a git repo: yes/no`, `Platform: linux`, the temp-dir line | `instructions/builtins.ts` `core/environment` | cwd; root = the git worktree root or cwd; git |
| 3g | The opencode tool's note on worktrees (`When you create a worktree …`), joined to 3f by a single `"\n"` | `tool/plugin/opencode.ts:105` (an instruction entry) | — |

## Host values (placeholders in the template)

| Placeholder | Value in a Harbor run | How the rebuild gets it |
|---|---|---|
| `${MODEL_NAME}`, `${MODEL_ID}` | `kit.glm-5.3-flash` | replay: read from the recorded prompt; live: `--model` |
| `${PROVIDER_ID}` | `openai` | replay: recorded prompt; live: `--provider` (default `openai`) |
| `${DATE}` | e.g. `Thu Nov 26 2026` (`toDateString`, local time zone) | replay: recorded; live: the host's clock |
| `${CWD}`, `${ROOT}` | `/app` and `/app`; in a git repo's subfolder the worktree root | replay: recorded; live: `--cwd` (root = cwd) |
| `${GIT}` | `no` for a plain `/app`, `yes` in a git repo (s3-git) | replay: recorded; live: `--git` |
| `${YEAR}` (websearch description, not the prompt) | `2026` | replay: the recorded tools; live: the clock |

Fixed under Harbor: `Platform: linux`, the temp dir `/tmp/opencode`, the skills, the Code Mode catalog. `OPENCODE_FAKE_VCS=git`
(Harbor's env) didn't change the git line for a plain directory.

## Mid-run changes

The instructions are re-read before every step. A change is sent as a system update in the conversation, not by
rewriting the system message: `Today's date is now: <date>` after local midnight, `The environment you are running in is
now:` …, AGENTS.md additions; the Chat lowering appends it to the previous user message (`"\n"`) or sends it as a user
message `<system-update>\n…\n</system-update>` (`ai/src/protocols/shared.ts:224-225`, `openai-chat.ts` `lowerMessages`).
Not rebuilt (NOTES.md gap 9); a Terminal-Bench run that crosses midnight would show it.

## Checked

Both captured variants (plain directory; git repo with a subfolder as cwd) are byte-identical in the rebuild's replay
(driver scenarios s1–s8). A board 2.2.6 trial shows the same parts in the same order (its record drops repeated lines,
so it can't confirm bytes).
