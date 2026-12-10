# omp 19.2.1: how the system prompt is built

Sources: `packages/coding-agent/src/system-prompt.ts` (`buildSystemPrompt`), `src/sdk.ts` (the call at ~4646 that sets
every switch), `src/prompts/system/system-prompt.md` (Handlebars template), `src/prompts/system/project-prompt.md`,
`src/prompts/system/personalities/default.md`, `src/prompts/system/date-cwd-reminder.md`,
`src/session/date-cwd-reminder.ts`. Checked against the captures (`README.md` §Method): `system-prompt-19.2.1.txt` is
the system message of run `s1`, request 1.

## Shape

The system prompt is a **list of blocks**; the Chat Completions encoder sends them as **one** `system` message joined
with `"\n\n"` (`convertMessages`: one message per block only when `compat.supportsMultipleSystemMessages`, which a
custom host does not set; `developer` role only when `model.reasoning && compat.supportsDeveloperRole`, false here):

1. **The template** `system-prompt.md`, rendered with ~40 switches (below).
2. **Eval prelude guidance**, one block per advertised eval prelude with guidance: here three (browser user sessions,
   `commit` namespace, `dsm` binary analysis), in that order.
3. **The project block** `project-prompt.md`: `<project-context>` with `<workstation>` (OS, arch, model), context
   files (`<repo-rules>`), AGENTS.md search results (`<dir-context>`), workspace tree (off), extra roots, active repo;
   then a closing `<critical>` list; then `--append-system-prompt` text if any. Placed last so sessions in different
   folders share the static prefix (cache).

Prepared in parallel under a 5 s deadline (`SYSTEM_PROMPT_PREP_TIMEOUT_MS`): custom prompt, append prompt, SYSTEM.md
discovery, context files, skills, workspace tree, active repo, personality override. **A step that times out is
replaced by its empty fallback** (and a warning on stderr): on a slow container start the prompt can lose its
AGENTS.md or skills. Not reproducible from the bytes alone; the recording shows which happened.

## Switches and their values in a headless run

| Switch | Value here | Why | Effect |
|---|---|---|---|
| `toolListMode` | true | native tools, no inline descriptors | `# Tool Inventory` is one comma-separated line |
| `tools` | the 11 tools + mounted commands `ast_edit`, `debug`, `lsp` | settings defaults | gates `{{#has tools …}}` paragraphs; **`lsp` counts as present** although it is only a bash command, so "Language server available: MUST use `lsp` …" is in |
| `mountedCommands` / `toolCommandDocs` | 3 commands, `tools.commandDocs: catalog` | `tools.commands: true` | `# Tool Commands` and "More commands (help on demand)" |
| `personality` | `default` | `personality` setting | `# Personality` + `# Tone` + `# Escalation` (from `personalities/default.md`; `~/.omp/agent/PERSONALITY.md` overrides) |
| `renderMermaid`, `renderSvg`, `renderEmbeds`, `autoGraph` | false | only with a TUI transcript | no "Visuals" bullets |
| `reactions` | false | needs a UI | |
| `intentTracing` | **false** | `tools.intentTracing` is unset, so it follows `isInteractiveHost()` | no intent field in tools, no "Most tools take `…`" line. A run with a TTY would differ |
| `delegationTier` | `balanced` | `sessionDelegationBias` | "Unfamiliar subsystem? Explore it with a read-only `scout` …" |
| `scoutAvailable`, `taskBatch`, `taskIrcEnabled` | true, true, true | defaults | "in one `tasks[]` batch", "B asks A via `write agent://<id>`" |
| `autoQaEnabled` | **true** | `dev.autoqa` default true (consent unset) | the "Automated QA … `report_issue`" critical block (reports are not pushed without consent) |
| `encourageEdits` | true | default | "File edits: MUST use `edit`; NEVER sed/perl/python edits." |
| `secretsEnabled`, `ovnfs`, `browserEnabled`, `computerEnabled`, `subagent` | false / unset | defaults | no secrets line, no ovnfs section; "No runtime for changed surface" bullet present |
| `skills`, `rules`, `alwaysApplyRules` | empty | none discovered | no `# Skills & Rules` |
| `includeWorkspaceTree` | false | default | no `<workspace-tree>` |
| `model` | `kit/kit.glm-5.3-flash` | `includeModelInPrompt` default | `- Model: <provider>/<id>` in `<workstation>` (the wrapper's provider id is part of the bytes) |

Internal URLs (`agent://`, `history://`, `local://`, `proc://`, `ssh://`, `mcp://`, `omp://`) come from
`InternalUrlRouter.describe(schemeHost)`; with `read` present only the short list is shown.

## Host values

| Where | Value | Placeholder |
|---|---|---|
| system, `<workstation>` | `- OS: ${os.platform()} ${os.release()}` (the container shows the **host kernel's** release) | `${OS_RELEASE}` |
| system, `<workstation>` | `- Arch: x64` | literal |
| system, `<workstation>` | `- Model: kit/kit.glm-5.3-flash` | config |
| system, `<repo-rules>` | each context file with its absolute path and content | run `r2` (re-captured 2026-11-26 13:58) |
| **first user message**, part 1 | `<system-reminder>\nToday: YYYY-MM-DD; current working directory: '<cwd>'. Do not repeat this information in your reply.\n</system-reminder>` | `${DATE}`, `${CWD}` |

The date and cwd are **not** in the system prompt (unlike pi's `<cwd>`): `date-cwd-reminder.ts` puts them in a
separate text part in front of the first user message, keeps the date the message was first sent with on resume
(changelog 18.16.0), and repeats it when the cwd or the day changes. After a handoff compaction the reminder becomes
the first part of the replacement user message (`compaction.md`).

## Context files

`loadProjectContextFiles` (cwd and ancestors; `AGENTS.md`, `CLAUDE.md`, `.cursorrules`, … per
`docs/context-files.md`): run `r2` (git repo + `AGENTS.md`) adds

```text
<repo-rules>
MUST follow these context files for all tasks:
<file path="${CWD}/AGENTS.md">
<the file's text, here "Use tabs.">
</file>
</repo-rules>
Context files above auto-loaded. NEVER `grep`/`glob` for `AGENTS.md`, `CLAUDE.md`, `.cursorrules`, or similar agent/context files: relevant files already in context; others noise.
```

inside `<project-context>`, after `</workstation>` and a blank line. A git repository alone adds nothing (no status
snapshot, unlike Hermes; `activeRepoContext` only appears in a folder of several checkouts).

## Not in the prompt

No git status, no directory listing, no date in the system message, no OS name beyond `os.platform() os.release()`,
no shell or user name. Prompt perturbation (`packages/ai/src/prompts/perturbation.ts`: per-install paraphrases of
prompt sentences and tool descriptions, keyed by `sha256("prompt-perturbation\0<installId>\0<source>")`) is **off**:
no shipped catalog rule enables the `prompt-perturbation` axis (checked in `packages/catalog/src/compat/rules.json`),
and `OMP_PROMPT_PERTURBATION` is unset. If a run ever had it on, every request's prose would depend on the install id
in `~/.omp`; the wrapper should keep the variable unset (or set `0` explicitly).

## Overrides that would change it (none used)

`--system-prompt`, `--system-prompt-template`, `--append-system-prompt`, `SYSTEM.md`/`SYSTEM_TEMPLATE.md` discovered in
the cwd or `~/.omp`, `systemPromptTemplates` per model, `PERSONALITY.md`, `NULL_PROMPT=true` (sends no system prompt),
`PI_INTENT_PROMPT`.
