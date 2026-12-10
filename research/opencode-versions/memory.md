# OpenCode 2.2.7: memory

Source: tag `v2.2.7` (`fedc6f20`), compared with `v2.2.6`. Paths under `packages/core/src/` unless they start with
`packages/`. Read only; nothing was run.

## Answer in one paragraph

**OpenCode has no memory between runs.** There is no memory tool, no notes file it writes for itself, and no learned
state that a later session reads. Within one `opencode run` the only "memory" is the session's own history (in SQLite)
and the compaction checkpoint that replaces it (`compaction.md`). What the model sees from disk is **instructions**
(AGENTS.md files, the skill list, date, environment), and those are re-read on every step, so a file the agent itself
writes (an `AGENTS.md`, a skill) can enter the prompt mid-run. In a fresh Harbor container nothing carries from one trial
to the next unless directories are mounted or the image is reused.

## Within a run

| Mechanism | Default under Harbor | Where | Model-visible? |
|---|---|---|---|
| Session history | on | SQLite `$XDG_DATA_HOME/opencode/opencode.db` (release channel; `OPENCODE_DB` overrides; `packages/cli/src/database-path.ts`) | yes: it is the context |
| Compaction checkpoint | on (auto) | a `compaction` message in the same DB | yes, as one user message |
| Instructions (date, env, AGENTS.md, skill list, MCP/codemode/reference guidance) | on | read from disk each step, baseline per session in DB tables `instruction_state`/`instruction_blob` (`session/instruction-state.ts`) | yes: system part 2, plus update messages |
| Todo list (`todowrite`) | **off**: flag `todo` is off in release builds (`tool/plugin/todo.ts:51-56`, `flag.ts:35`) | — | no |
| Goal loop (`/goal`) | off unless the prompt is a `/goal` command | plugin storage (`plugin/goal.ts:28`, `:43-59`) | yes, when active (reminder, continuations, judge calls) |
| Tool-output files | on, for outputs > 2,000 lines / 50 KiB | `$XDG_DATA_HOME/opencode/tool-output/tool_<id>`, kept 7 days (`tool-output.ts:13-16`, `:88-92`) | the path appears in the truncated result; the model can read the file back |
| Snapshots (git, for revert/diff) | on | data dir | no |
| models.dev cache, well-known sources | on | KV in the DB | no (affects model limits, see `side-calls-other.md`) |

### Instructions, re-read every step

- **Built-ins** (`instructions/builtins.ts:22-53`): `Today's date: <Date.toDateString()>` and an environment block
  (working directory, workspace root, "Is directory a git repo", platform, and `Prefer <os.tmpdir()>/opencode over generic
  system temporary directories…`).
- **AGENTS.md** (`config/plugin/instruction.ts:41-94`): the global `$XDG_CONFIG_HOME/opencode/AGENTS.md`, then every
  `AGENTS.md` from the working directory up to the project root (or to `$HOME` when the working directory is under it),
  nearest first. **`CLAUDE.md` is not read** (`.claude` is only read for skills, `packages/cli/src/server-process.ts:127`).
  Plus config `instructions` entries (paths, globs, URLs; URLs fetched when config loads, `:148-177`).
  `OPENCODE_DISABLE_PROJECT_CONFIG=1` turns project discovery off (`packages/server/src/routes.ts:144`).
- **Skills** listed in the instructions (`skill/instructions.ts:25-76`): built-ins `opencode` and `report`
  (`plugin/skill.ts`), plus `skill/` and `skills/` under each config directory (global `$XDG_CONFIG_HOME/opencode`,
  project `.opencode`), `.claude/skills` and `.agents/skills` (`config/plugin/compatibility.ts:45`, `:84`), and config
  `skills` entries (directories or URLs; a URL's `index.json` is downloaded into the cache, `skill/discovery.ts:90-103`).
  `OPENCODE_DISABLE_CLAUDE_CODE(_SKILLS)=1` drops the `.claude`/`.agents` roots.
- **Updates**: before each step `InstructionState.prepare` (`runner/llm.ts:231`) compares the current values with the
  session's stored baseline; a change is published as `InstructionsUpdated` with rendered text
  (`session/instruction-state.ts:38-60`) and sent as a **system-role message in the middle of history**
  (`runner/to-llm-message.ts:259-260`). Examples: `Today's date is now: <date>` when a run crosses local midnight
  (`builtins.ts:30`); a changed environment block; an `AGENTS.md` the agent creates in the project; skill changes ("The
  following skills have changed…", `skill/instructions.ts:43-44`). The summary prompt tells the summarizer to leave
  instructions out because "The next agent receives current versions of all of these separately" (`session/compaction.ts:216`).

### Goal plugin (the only loop that acts at idle)

Inactive unless a `/goal <objective>` command set a goal. When active: a reminder user message is inserted near the
tail of every primary request (`plugin/goal.ts:220-231`, not persisted, not added to compaction requests), and when the
session would go idle the `experimental.idle` hook (`runner/llm.ts:178-189`) runs a **judge request**
(`ctx.session.generate`, full history + the judge prompt, `goal.ts:104-136`) and may add a continuation (up to 50
rounds, `:16`). A goal left active by an earlier process is paused at startup (`:318-341`).

## Across runs and Harbor trials

- A new `opencode run` always creates a new session unless `--continue`/`--session` is passed
  (`packages/cli/src/run/run.ts:96-116`); Harbor passes neither. Nothing from earlier sessions is injected: no summary
  of past sessions, no recall.
- Everything OpenCode stores lives in the XDG directories of the container user: `$XDG_DATA_HOME/opencode` (DB with
  sessions, KV, instruction baselines; `tool-output/`; `log/`; snapshots), `$XDG_CACHE_HOME/opencode` (`bin/rg` if
  downloaded, skill URL cache, npm packages for formatters/plugins), `$XDG_STATE_HOME/opencode`, `$XDG_CONFIG_HOME/opencode`
  (Harbor's `opencode.json`). In a fresh Terminal-Bench container per trial, **none of it survives**. If a job reused
  a container or mounted these directories, the only cross-run effects would be: the cached models.dev catalog (model
  limits), a cached `rg`, and files a previous agent wrote into config/skill/AGENTS.md locations. Old sessions would sit
  in the DB but are not read.

## What a wrapper (Mouseion bare runner) must carry

No memory state, but these inputs decide the bytes of the prompt and must be pinned or recorded per trial:

| Input | Why |
|---|---|
| `opencode.json` (provider ID, package, baseURL, model entry, any `limit`, `compaction`, `warming`, `plugins`) | Provider ID decides catalog inheritance (model limits → compaction ceiling, `max_tokens`) and which local-discovery plugin probes the base URL |
| The models.dev catalog actually used (bundled snapshot vs the copy fetched at startup) | Limits; pin with `OPENCODE_MODELS_PATH` or `OPENCODE_DISABLE_MODELS_FETCH=1` |
| Working directory, project root, git yes/no, `os.tmpdir()` | Environment block |
| Local date at each step (and timezone) | `Today's date:` and mid-run date updates |
| `AGENTS.md` files from `$XDG_CONFIG_HOME/opencode` and the cwd→root walk; skills in the listed directories | Instructions part and update messages |
| Tool-output file names (`tool_<id>`, time-based) | They appear verbatim in truncated tool results |
| Channel/version/client (`User-Agent: opencode/latest/2.2.7/cli`, flags) | Headers; flag defaults (todo, background compaction) depend on the channel |

## 2.2.6 → 2.2.7

No change to instructions, skills, session storage or the goal plugin's memory behaviour. The `todo` flag is still off
in release builds; 2.2.7 adds flags `codemode_vm` and `console_watches` (`packages/schema/src/config/flag.ts:18-20`),
both off and neither a memory.

## Not verified

- That Harbor's container has no pre-existing `AGENTS.md`, `.opencode/`, `.claude/skills` or `.agents/skills` in the
  task's working directory or `$HOME` (task images may ship some).
- The exact text of AGENTS.md update messages (`Instructions.renderUpdate` for `core/instructions` was not traced).
- DB table names are from `session/sql.ts:169-174`, not from a schema dump of a real database.
- That release binaries carry channel `latest` (and hence `todo` off): from the build script, not a binary.
