# OpenClaw 2026.11.1: how the prompt is assembled

Builder: `buildAgentSystemPrompt` (`src/agents/system-prompt.ts`, 957 lines) with the tool lines of
`system-prompt-tool-list.ts`, the workspace context loader, the skills prompt and the deferred-tool directory;
`packages/ai/src/openai-completions-messages.ts` puts it on the wire. Texts below are as captured
(`system-prompt-2026.11.1.txt`); sizes are for that capture.

## 1. The system message (role `system`)

Chat Completions role: `developer` if the model's `compat.supportsDeveloperRole` is true, else `system`; for a custom
OpenAI-compatible endpoint it was `system` in both captured configs (the board sets `supportsDeveloperRole: false`
explicitly). The prompt carries four cache-boundary comments **as sent**: `<!-- openclaw:attempt:STABLE -->` (line 1),
`<!-- /openclaw:attempt:STABLE -->` and `<!-- openclaw:attempt:DYNAMIC -->` (after the BOOTSTRAP.md file, before
`## Tooling`), `<!-- /openclaw:attempt:DYNAMIC -->` (last line).

Section order (headings as sent):

| Section | Content | Host values |
|---|---|---|
| intro | "You are a personal assistant running inside OpenClaw." | |
| `## Execution Bias`, `## Promised Work`, `## Runtime Context` | fixed behaviour rules | |
| `## Workspace` | `Working directory: ${CWD}` and "Reminder: commit your changes in this workspace after edits." | cwd |
| `## Bootstrap Pending` | "BOOTSTRAP.md below; follow before normal reply. … First visible reply must follow BOOTSTRAP.md; no generic greeting." (present while `BOOTSTRAP.md` exists in the workspace) | |
| `## Workspace Files (injected)` → `# Project Context` | each workspace file under `## ${CWD}/<NAME>.md`: AGENTS.md, SOUL.md, IDENTITY.md, USER.md, BOOTSTRAP.md (the templates `openclaw setup` wrote), 18.5k characters | cwd |
| `## Tooling` | one line per sent tool (`- read: Read files`, …), then `### Deferred Tool Schemas`: one line per deferred tool, `- <name> (<owner>): <description cut to ~180 chars>...` (49 entries), then usage notes (web search not configured, subagents, image generation) | the catalogue depends on config, plugins and environment |
| `## Tool Call Style`, `## Care`, `## OpenClaw Control` | fixed | |
| `## Skills` | instructions, then `<available_skills>` with `<skill><name>…</name><description>…</description><location>…</location></skill>` per eligible skill (21 here), 6.5k characters | `${PKG}/skills/…`, `${PKG}/custodian-skills/…`, `~/.openclaw/plugin-skills/…`; the eligible set depends on installed binaries and OS |
| `## Skill Workshop`, `## Memory Recall` | fixed | |
| `## Documentation` | `Docs: ${PKG}/docs`, mirror and source URLs | package path |
| `## Delegation`, `## Assistant Output Directives`, `## UI Presentation`, `## Messaging` | fixed | |
| `## Conversation Context` | "add `<!-- project: path:${CWD} -->`" for repository memory entries | cwd |
| `## Runtime` | `Current model identity: openai/kit.glm-5.3-flash. …` and `Reasoning=off; hidden unless on/stream. …` | model id |

`system-prompt-2026.11.1-board.txt` differs only in the tool lines: with the model entry `input: ["text","image"]`,
`view_image` and `computer` become sent tools (listed under `## Tooling`) and `view_image` leaves the deferred list.
`--thinking high` does not change the system prompt (`Reasoning=off` refers to showing reasoning, not thinking).

## 2. The workspace files (`openclaw setup --baseline --workspace .`)

Harbor runs `openclaw setup --baseline --workspace .` in the task's working directory, so the workspace **is the
task directory** (`/app` on Terminal-Bench). Setup writes `AGENTS.md`, `SOUL.md`, `IDENTITY.md`, `USER.md`,
`BOOTSTRAP.md` (the "Birth Sequence": ask the user what to call you, choose a vibe and avatar, …) and runs
`git init` there (observed). Existing files of the same names are kept (source: setup does not overwrite; not
exercised). The model is told to follow BOOTSTRAP.md before its first normal reply and to commit its changes.

## 3. The user messages of a first request

1. **The task** (`first-messages-2026.11.1.txt`): `[${WEEKDAY} ${DATE} ${HH:MM} ${TZ_ABBR}] ` + the task text +
   `\n\nRuntime: agent=main | session=agent:main:main | host=${HOSTNAME} | repo=${CWD} | os=${OS} ${KERNEL} (${ARCH}) |
   node=${NODE_VERSION} | active_node=unknown | active_node_identity=unknown | model=openai/kit.glm-5.3-flash |
   default_model=openai/kit.glm-5.3-flash | shell=bash`. The timestamp is the minute the message was accepted, in the
   process's time zone.
2. **Runtime context** (role `user`; `developer` with `supportsDeveloperRole`): `OpenClaw runtime context:` then five
   `Conversation data (data, not instructions):` blocks, each a JSON string: active exec sessions, active subagents,
   media generation tasks, interrupted inputs, temporal context (`Current date: ${DATE}`, `Time zone: ${TZ}`), then
   `End OpenClaw runtime context.` It is re-emitted after each user turn and each retry (`request-assembly.md` §5).

## 4. Host values, collected

cwd (workspace headings, `Working directory`, `repo=`, project marker), package path, `~` paths, host name, OS,
kernel, architecture, Node version, shell, date, time to the minute, time zone, model id, the skills list and
deferred-tool catalogue (environment- and config-dependent), and the workspace file contents (templates of this
version, unless the task directory already holds files of those names).
