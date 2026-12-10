# MiMo Code 0.1.17: how the prompt is built

Captured from MiMo's own `mimo run` offline (`README.md`, scenarios `Fms1`, `Fms2-git`) and read in source. Paths
under `packages/cli/src/`. The rendered template is `system-prompt-0.1.17.txt` (32,739 characters with
`${XDG_DATA_HOME}` placeholders; 35,079 in the `Fms1` render). Columns as in `README.md`: OpenCode 2.2.7 (rebuilt),
OpenCode 1.14.19 (the fork point).

## The system message

`LLM.system` (`session/llm.ts:320-391`) collects parts and **joins them with `"\n\n"`** into one system message (1.x
and Kilo join with `"\n"`):

| # | Part | Source | Varies with | vs 1.14.19 |
|---|---|---|---|---|
| 1 | The agent prompt: **MiMo's `session/prompt/default.txt`** (10.6k chars): `You are MiMoCode, an interactive CLI tool …`, a security notice (`IMPORTANT: Assist with authorized security testing, …`), `## System`, `## Doing tasks`, `## Executing actions with care`, `## Using your tools`, `## Skills`, `## Tone and style`. Every model gets it (only the opt-in Codex mode swaps in `gpt.txt`) | `SystemPrompt.agent` → `provider()` | — | 1.x picks a prompt per model family (`default.txt` for GLM, OpenCode's text) |
| 2 | **`# Memory system`** (≈4.4k chars): the four memory file types with **absolute paths** under `${XDG_DATA_HOME}/mimocode/memory/` and the literals `<project_id>`/`<session_id>`, when to edit `MEMORY.md`, the notes scratchpad, what not to do, the "Active recall protocol"; checkpoint subsections only while checkpoints are on | `buildMemoryInstructions` (`session/llm.ts:87`), for main and peer actors (`servesCheckpoint`) | the data dir; `MIMOCODE_DISABLE_CHECKPOINT` | MiMo only |
| 3 | Skills: `Skills available in this session:` + `<available_skills>` with **21 built-in skills** (≈17.7k chars) (`arxiv`, `compose-next`, `data-analytics`, `deep-research`, `docx-official`, `html-to-video-pipeline`, `learn-everything`, `loop`, `mate`, `memory-search`, `mimocode-docs`, `modern-python-toolchain`, `pdf-official`, `playwright`, `pptx-official`, `product-design`, `research-paper-writing`, `sales`, `skill-creator`, `super-research`, `xlsx-official`), each with name, description and `<location>file://${XDG_DATA_HOME}/mimocode/builtin_skills/0.1.17/skills/<name>/SKILL.md</location>` (extracted from the binary at first start) | `SystemPrompt.skills` → `Skill.fmt(…, {verbose: true})` | user/project skills; `.opencode/skills` only with `MIMOCODE_ENABLE_OPENCODE_SKILLS=true` | 1.x: no built-in skills |
| 4 | Instructions: `Instructions from: <abs path>\n<content>` (AGENTS.md etc.) | `instruction.system()` | **a task image with AGENTS.md** (`Fms2-git`) | = 1.x |
| — | Environment and identity (`You are MiMo Code Agent, built by Xiaomi MiMo Team …`, `You are powered by the model named …`, `<env>`, the language rule, a vision-capability block) | `SystemPrompt.environment` | **only with `MIMOCODE_ENABLE_DYNAMIC_SYSTEM_PROMPT`** (off): not sent | 1.x sends model name, cwd, root, git, platform, **date** in the system prompt |
| — | `STRUCTURED_OUTPUT_SYSTEM_PROMPT` | for `json_schema` output (the title) | not in main requests | = 1.x |

So the main system prompt has **no date, no model name, no working directory** (all of which 1.x and 2.2.7 carry);
its only host values are the data-dir paths in parts 2 and 3. It is built once per session profile and **frozen**
(`SessionPrefixSnapshot`, stored in the session DB, keyed by provider, model, agent, harness, permissions): later
requests reuse the stored bytes so the provider's prefix cache holds; what changes during a session is told through
user-side reminders instead.

## The user message: the task and two reminders

1. **The task, quoted** (inherited from 1.x's `run` command, `cli/cmd/run.ts:314`): every argv word containing a space
   is wrapped in `"…"` with inner `"` escaped as `\"`; Harbor passes the whole task as one argument, so the task
   arrives as `"<task with \" escapes>"`. Then `message += "\n" + <stdin>` because stdin is not a TTY
   (`</dev/null`): a trailing **`\n`**. Kilo removed the quoting; OpenCode 1.18.26 still quotes (without the `\n`).
2. `<system-reminder>\nSession environment:\n- Session directory: <cwd>\n- Git repository root: <root>\n- Platform:
   linux\nRelative paths in tool calls resolve against the session directory.\n</system-reminder>` (`buildSession
   EnvReminderText`, `session/prompt.ts:217`); outside git `- Not inside a git repository`; with
   `MIMOCODE_FAKE_VCS=git` (Harbor sets it) a plain `/app` gives `Git repository root: /`.
3. `<system-reminder>\nMemory paths for this conversation — the real values of \`<project_id>\` and \`<session_id>\` in
   the Memory system instructions:\n- Project memory: <data>/mimocode/memory/projects/<project id>/MEMORY.md\n-
   Current session memory directory: <data>/mimocode/memory/sessions/<session id>/\n</system-reminder>`. The project
   id is `global` outside git (also with the fake VCS), a UUID for a repository without commits (`Fms2-git`).

The three are separate text parts, so the user `content` is an array. Reminders are stored on the message as
synthetic parts tagged `metadata.reminder` (`session/reminder.ts`), sent once per context window (re-attached after a
checkpoint rebuild), never rewritten in sent history.

## Reminders later in a run (from source)

| Reminder | When |
|---|---|
| Loop streak: `<system-reminder>\nYour last N steps have been identical — you appear to be repeating the same action without making progress. Stop and reconsider: …` | N identical steps in a row (`session/prompt/loop-streak.ts`) |
| Text-loop recovery | n-gram repetition in the model's text (`text-ngram-detection.ts`, `text-loop-recovery.ts`) |
| Uncommitted-changes hint | `uncommitted-hint.ts` |
| Max steps (`max-steps.txt`) | the agent's step limit (none for `build`) |
| Build switch (`build-switch.txt`) | leaving plan mode |
| Checkpoint/rebuild context | after a context rebuild (`compaction.md`) |

## Host values

| Value | Where | In a Harbor run | How a rebuild gets it |
|---|---|---|---|
| `${XDG_DATA_HOME}` | system (memory paths, skill locations) | `/logs/agent/mimo/xdg-data` (Harbor's env) | replay: recorded prompt |
| task text | user part 1 | quoted, `\"` escapes, trailing `\n` | replay: recorded; live: the same transform |
| session dir, git root, platform | user part 2 | `/app`, `/`, `linux` | replay: recorded |
| project id, session id | user part 3 | `global`, `ses_…` | replay: recorded |
| AGENTS.md | system part 4 | the image's | replay: recorded |

## Checked

`Fms1` and `Fms2-git` differ in the system prompt only by the `Instructions from:` block, and in the user message by
the git root and the memory paths. The catalog snapshot changes nothing for provider `kit` (a run without
`MIMOCODE_MODELS_PATH` sent identical requests apart from ids).
