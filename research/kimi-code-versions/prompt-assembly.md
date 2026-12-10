# Kimi Code 2.2.0: how the prompt is assembled

Source: tag `@moonshot-ai/kimi-code@2.2.0`, `packages/agent-core-v2/src/app/agentProfileCatalog/{system.md,profile-shared.ts}`,
`agent/profile/context.ts` (cwd listing, AGENTS.md), `agent/permissionMode`, the date reminder; every byte below was
produced by the shipped `dist/main.mjs` offline (README §Method) and the board-like render equals the board trial's
recorded system prompt (`profile.bind` in its `wire.jsonl`) character for character.

## 1. Where the prompt lives

| Place | What | Size (regex-log, Harbor) |
|---|---|---|
| `messages[0]`, `system`, one string | `system.md` rendered (identity, communication, tool use, coding, risky actions, delivering work, context management, environment, project information with AGENTS.md, skills) | 8,258 chars with `/app` (`system-prompt-2.2.0.txt`) |
| `messages[1]`, `user`, string | the task, verbatim | |
| `messages[2]`, `user`, string | `<system-reminder>\nToday's date is ${DATE}. The current date is restated in a reminder whenever it changes; rely on the latest such reminder for the current date. DO NOT mention this to the user explicitly.\n</system-reminder>` (ISO date) | 227 chars |
| `messages[3]`, `user`, string | `<system-reminder>\nAuto permission mode is active. …\n</system-reminder>` (headless `--prompt` runs in `auto` permission mode) | 508 chars |
| `tools` | 26 tools, ~79 KB compact | the bulk of the board's ~21k-token fixed overhead |

The three user messages are **separate messages** (never merged), each a plain string; the task comes first, the
reminders after it (`first-messages-2.2.0.txt`).

## 2. The template (`system.md`, `${…}` variables, `renderPrompt`)

```text
You are ${product_name}, an interactive general AI agent running on a user's computer.
…
${role_additional}                                  ('' for the main agent; the subagent role prefix for subagents)
# Communicating with the user … ${reply_style_guide} … ${notify_user_guidance}
# Tool use / # Coding / # Risky actions / # Delivering work / # Context management
# Environment
You are running on **${os}**; the Bash tool executes commands using **${shell}**. …
${windows_notes}
The current working directory is `${cwd}`. …
The directory listing of current working directory is:
```
${cwd_listing}
```
${additional_dirs_section}
# Project information … The applicable `AGENTS.md` instructions are:
```````
${agents_md}
```````
${skills_section}${plugin_sections}
```

| Variable | Harbor value | Source |
|---|---|---|
| `product_name` | `Kimi Code CLI` | default |
| `os`, `shell` | `Linux`, `` bash (`/bin/bash`) `` | detected |
| `cwd` | `/app` (`${CWD}` in the files here) | process cwd |
| `cwd_listing` | `(empty directory)`, or a two-level tree: directories first then files, each sorted with `localeCompare`, `├── `/`└── `/`│   ` connectors, `name/` for directories, hidden directories collapsed (`.git/` listed, not opened), at most 30 entries at the top and 10 per subdirectory, then `└── ... and N more entries` / `... and N more` | `listDirectory` |
| `agents_md` | empty, or each found file as `<!-- From: <path> -->\n<content>`: `${KIMI_CODE_HOME}/AGENTS.md`, `~/.agents/AGENTS.md`, then from the git root down to the cwd `.kimi-code/AGENTS.md` and `AGENTS.md` | `loadAgentsMdForRoots` |
| `skills_section` | `# Skills` + fixed prose + `### Built-in` with three skills (`check-kimi-code-docs`, `update-config`, `write-goal`), descriptions cut to 247 characters plus `...` (250 in all), each with `Path: builtin://…` | skills service; `--skills-dir` (Harbor `skills_dir`) adds an `Extra` scope |
| `plugin_sections`, `additional_dirs_section`, `windows_notes`, `notify_user_guidance` | empty | |

A git repository adds **nothing** to the system prompt beyond the listing (`.git/` appears in the tree); an
`AGENTS.md` adds its content (`system-prompt-2.2.0-git-agents-md.txt`). There is **no date** in the system prompt
(the date reminder carries it), and no username, hostname or home directory.

## 3. What changes during a run

- **Date reminder:** restated as a new user message when the date changes (a run crossing midnight gets a second one).
- **Permission reminder:** sent once at the start of the turn.
- **Other injections** (by `origin.kind: injection`): AGENTS.md reminders when the agent enters a subdirectory with its
  own AGENTS.md (`agentsMdReminder`), interruption reminders, plan mode; none in the board trial.
- The system prompt is fixed for the session (`systemPromptHash` equal on every `llm.request` of the board trial).

## 4. Host values a rebuild must supply

`${CWD}`, the cwd listing, AGENTS.md files, `${DATE}` (ISO, the reminder), and `${SESSION_ID}` (the
`prompt_cache_key`, `session_<uuid4>` created per run; `request-assembly.md`). The tool descriptions contain no host
values except what the capabilities decide (§ tools).

## 5. Tools and capabilities

`tools-2.2.0.json` (26, alphabetical: Agent, AgentSwarm, AskUserQuestion, Bash, CreateGoal, CronCreate, CronDelete,
CronList, Edit, EnterPlanMode, ExitPlanMode, FetchURL, GetGoal, Glob, Grep, Read, ReadMediaFile, SetGoalBudget, Skill,
TaskList, TaskOutput, TaskStop, TodoList, UpdateGoal, WaitFor, Write). `KIMI_MODEL_CAPABILITIES` decides two of them:
with the default `image_in,thinking` (Harbor sets nothing) `ReadMediaFile` is present and the `Agent` description
mentions images; with `thinking` only (the board's wiring on some runs) there are 25 tools (about 4.2 KB less per request).
The board trial checked here had all 26.

`AskUserQuestion` stays declared although the permission reminder forbids calling it in auto mode.
