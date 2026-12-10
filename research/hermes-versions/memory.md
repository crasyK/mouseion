# Hermes Agent 0.22.6: memory and skills

Source: tag `v0.22.6` (`f0d94882`), compared with `v0.22.1` (`297552a9`). Main files: `tools/memory_tool.py`,
`tools/memory_tool_store.py` (built-in memory), `agent/agent_init.py` (`_init_memory`, `:1210-1281`),
`agent/system_prompt.py` (where the blocks go), `agent/prompt_builder.py` (guidance texts, skills index),
`tools/session_search_tool.py`, `tools/skill_manager_tool.py`, `tools/skills_tool.py`, `tools/skills_sync.py`,
`tools/skill_usage.py`, `agent/background_review.py`, `agent/turn_finalizer.py`, `agent/curator.py`,
`agent/oneshot_footprint.py`, `gateway/session_finite.py`, `hermes_cli/config_defaults.py`. Harbor's adapter:
`harbor/agents/installed/hermes.py` in the `harbor==0.27.0` wheel. Line numbers are v0.22.6.

Rendered in a scratch venv (network blocked): the memory blocks from a sample `MEMORY.md`/`USER.md`, the guidance
texts, the `memory` tool schema with memory enabled, and two store results. No tool handler, agent loop or model was
run. "Verified" below means read in source and, where stated, rendered; "inferred" means read but not exercised.

## Summary

Hermes has four kinds of state that outlive a session, all under `HERMES_HOME` (`/tmp/hermes` in Harbor):

| State | Where | Written by | Reaches the model |
|---|---|---|---|
| Agent notes | `memories/MEMORY.md` (entries separated by `\n§\n`, ≤ 2,200 chars) | `memory` tool (`target='memory'`) | system prompt block, frozen at session start |
| User profile | `memories/USER.md` (≤ 1,375 chars) | `memory` tool (`target='user'`) | system prompt block, frozen at session start |
| Skills (procedural memory) | `skills/[category/]<name>/SKILL.md` (+ `references/ templates/ scripts/ assets/`) | `skill_manage`; bundled ones copied in by `sync_skills` | index in the system prompt; bodies via `skill_view` |
| Session history | `state.db` (SQLite, FTS5) | the gateway (single writer) | `session_search` tool results; compaction's recovery pointer |

**In Harbor 0.27.0's configuration memory is off**: `memory.memory_enabled: false` and `user_profile_enabled: false`
(`hermes.py:328-331`) make the `memory` tool unavailable (its `check_fn` is `memory_enabled or user_profile_enabled`,
`memory_tool.py:313-319`), no store is loaded and no memory block or memory guidance is rendered. Skills and
`session_search` stay on. Every trial starts from a fresh container, so nothing persists between trials.

**In a `chat -q` run Hermes never reviews a turn by itself**: the post-turn "should anything be saved?" fork is off
for finite (one-shot) turns. Memory and skills grow only when the model calls `memory` or `skill_manage` during the
task.

## Built-in memory (MEMORY.md, USER.md)

**Store** (`MemoryStore`, `memory_tool_store.py:177-740`): two lists of entries persisted to
`HERMES_HOME/memories/{MEMORY,USER}.md` (`get_memory_dir`, `memory_tool.py:38-40`), joined with `ENTRY_DELIMITER =
"\n§\n"`, written atomically under a `.lock` file. Limits from config `memory.memory_char_limit: 2200`,
`memory.user_char_limit: 1375` (`config_defaults.py:1306-1307`), counted on the joined text. Duplicates are dropped on
load; entries matching the strict threat patterns are shown in the prompt as `[BLOCKED: <file> entry contained threat
pattern(s): ... Removed from system prompt; use memory(action=remove, target='<t>') to delete the original.]`
(`:223-257`).

**Loaded once, frozen** (verified): `_init_memory` builds the store and calls `load_from_disk()` when the agent is
built (`agent_init.py:1233-1250`), which renders `_system_prompt_snapshot`. `format_for_system_prompt` returns that
snapshot, not the live entries (`memory_tool_store.py:649-652`): writes during a session go to disk but don't change
the prompt. The snapshot is re-read only when the system prompt is rebuilt, i.e. at a compaction
(`invalidate_system_prompt`, `agent/system_prompt.py:816-834`); a compaction after a memory write therefore changes
the system prompt bytes.

**Prompt blocks** (verified, rendered from a sample store): in the volatile tier after the skills index, one part per
store, joined with the other parts by `\n\n` (`agent/system_prompt.py:522-547, 787`):

```text
══════════════════════════════════════════════
MEMORY (your personal notes) [6% — 132/2,200 chars]
══════════════════════════════════════════════
The sandbox images run Debian with python3 at /usr/bin/python3.
§
Terminal-Bench tasks check files under /app; tests live in /tests.

══════════════════════════════════════════════
USER PROFILE (who the user is) [4% — 62/1,375 chars]
══════════════════════════════════════════════
User runs headless benchmark trials; no one answers questions.
```

The rule is 46 × `═`; the bracket is `min(100, int(chars/limit×100))% — chars/limit chars` with thousands separators
(`_render_block`, `:669-675`; `_usage_pct`, `:320-322`). An empty store contributes nothing.

**Guidance** (verified, rendered): in the stable tier, after "# Parallel tool calls", one paragraph made of
`build_memory_guidance(...)`, `SESSION_SEARCH_GUIDANCE` and `SKILLS_GUIDANCE` joined by single spaces, each only when
its tool is present (`agent/system_prompt.py:274-298`, `agent/prompt_builder.py:195-261`). With both stores and
`skill_manage`:

```text
You have persistent memory, carried across sessions and loaded into each new session's context; the memory tool's schema defines what belongs there. Skills come first: when you learn something while doing a task — a procedure, a pitfall, and the user's preferences and corrections for that kind of work — record it in the skill you used or built for the task (skill_manage), where it loads only when relevant. Memory is the narrow exception for facts that apply to EVERY session regardless of task (who the user is, environment facts, standing conventions with no task home); it has a hard character budget, so when it fills, replace or consolidate stale entries rather than skipping the save. Write entries as declarative facts, not instructions to yourself: 'User prefers concise responses' ✓ — 'Always respond concisely' ✗ (imperative phrasing gets re-read as a directive in later sessions and can override the user's current request). A fact stale within a week belongs in session history; procedures and workflows belong in skills. When the user references something from a past conversation or you suspect relevant cross-session context exists, use session_search to recall it before asking them to repeat themselves. When you work out a non-trivial workflow, record it with skill_manage for future reuse.
```

With only the user profile enabled the first sentence becomes `You have a persistent user profile, carried across
sessions and loaded into each new session's context; save durable facts about the user with the memory tool
(target='user') — the built-in notes store is disabled, so never target='memory'.` With memory off (Harbor) the
paragraph starts at `When the user references ...` if `session_search` is present.

**Enabling memory changes other bytes too** (verified in source): the `memory` tool joins `tools` (sorted by name,
`tools/registry.py:884`), and `delegate_task`'s description line "Children cannot call ..." names `memory` when it is
available (`model_tools.py:394-420`). The `memory` tool schema with both stores enabled (rendered via the registry,
key order as built):

```json
{"type": "function", "function": {"name": "memory",
 "description": "Save durable facts to persistent memory that survive across sessions. Memory is injected into every future turn, so keep entries compact and high-signal.\n\nHOW: make ALL your changes to one target in ONE call via an 'operations' array (each item: {action, content?, old_text?}). The batch applies atomically and the char limit is checked only on the FINAL result — so a single call can remove/patch stale entries to free room AND add new ones, even when an add alone would overflow. The response reports current/limit chars and confirms completion; one batch call finishes the update, so don't repeat it.\n\nWHEN: only for facts that apply to EVERY session regardless of task: who the user is, stable environment facts, standing conventions with no task home. Anything learned while doing a task (procedures, pitfalls, and the user's preferences and corrections for that kind of work) belongs in the task's skill via skill_manage, where it loads only when relevant; memory is injected into every turn and must stay small.\n\nIF FULL: an add is rejected with the current entries shown. Reissue as ONE batch that removes or shortens enough stale entries and adds the new one together.\n\nTARGETS: 'user' = who the user is (name, role, preferences, style). 'memory' = your notes (environment, conventions, tool quirks, lessons).\n\nSKIP: trivial/obvious info, easily re-discovered facts, raw data dumps, task progress, completed-work logs, temporary TODO state (use session_search for those). Reusable procedures belong in a skill, not memory.",
 "parameters": {"type": "object", "properties": {
   "target": {"type": "string", "enum": ["memory", "user"], "description": "Which memory store: 'memory' for personal notes, 'user' for user profile."},
   "operations": {"type": "array", "description": "Changes applied atomically in one call against the final char budget; a single change is a one-item list.",
     "items": {"type": "object", "properties": {
       "action": {"type": "string", "enum": ["add", "patch", "remove"]},
       "content": {"type": "string", "description": "Required for 'add' and 'patch'. For 'add', the new entry. For 'patch', the text that replaces old_text; the rest of the entry is kept."},
       "old_text": {"type": "string", "description": "REQUIRED for 'patch' and 'remove': text from one entry. 'patch' replaces exactly this span (it must occur once in the entry); 'remove' deletes the whole entry. Omit for 'add'."}},
     "required": ["action"], "additionalProperties": false}}},
 "required": ["target", "operations"]}}}
```

With one store enabled, `target.enum` has one value and the TARGETS sentence is replaced (`_SINGLE_TARGET_TEXT`,
`memory_tool.py:442-450`).

**Results** (verified for two cases): success is TERMINAL JSON without the entries, e.g.
`{"success": true, "done": true, "target": "memory", "usage": "6% — 148/2,200 chars", "entry_count": 3, "message":
"Entry added.", "note": "Write saved. This update is complete — do not repeat it."}`; an over-budget add returns
`{"success": false, "error": "Memory at 148/2,200 chars; adding this entry (3000 chars) would exceed the limit by 951
chars. Retry as ONE 'operations' batch that removes or shortens (patch) stale entries from current_entries below to
free at least 951 chars AND adds this entry — the limit is checked only on the batch result.", "current_entries":
[...], "usage": "148/2,200"}`. After three failed consolidations in one turn the result becomes terminal ("Memory
consolidation failed N times this turn. Stop retrying memory calls ...", `:206-221`). Other texts (missing or wrong
target, disabled store, no match, ambiguous match) are in `memory_tool.py:321-350` and `memory_tool_store.py:41-175`;
`tool-results.md` covers result framing.

**Write approval** `memory.write_approval: false` (default): writes apply directly.

**External memory providers** (`memory.provider`: honcho, mem0, supermemory, ... ; default empty) add their own
tools, a prompt block, pre-compaction context and session-end extraction calls (`agent/memory_manager.py`); all are
inactive with the default empty provider and are out of scope here.

## Skills

**Bundled skills are copied into `HERMES_HOME/skills/`** by `sync_skills()` (`tools/skills_sync.py:396-494`), run at
gateway start (`gateway/run_bootstrap.py:139-144`) and at CLI startup (`hermes_cli/main.py:1033-1047`). A manifest
`skills/.bundled_manifest` (`name:hash` lines) records each copied skill's origin hash: new bundled skills are
copied, a bundled skill updates only if the user copy still matches its origin hash (else "user-modified", kept), a
same-named existing skill is never overwritten (`_install_new_skill`, `:308-328`), deleted ones are not re-added. This
is where the board prompt's long `<available_skills>` index comes from.

**Index in the system prompt** (`build_skills_system_prompt`, `agent/prompt_builder.py:1299-1356`): first part of the
volatile tier. In a one-shot session (verified in source) the block is

```text
## Skills
Scan the skills below and load one with skill_view(name) only when it carries domain knowledge you lack for THIS task (an API, a tool's commands, a project's conventions). Do not load general process skills (testing, debugging, review methodology) for work you already know how to do.

<available_skills>
  <category>:
    - <name>: <description>
  ...
</available_skills>
```

(`ONESHOT_SKILLS_LOAD_GUIDANCE`, `agent/oneshot_footprint.py:53-57`; categories sorted, names sorted, a one-skill
category printed as one top-level row; non-coding categories may be demoted to `[names only]`). Interactive sessions
get the longer "you MUST load it ... offer to save as a skill" text instead. The index is cached in memory and in
`HERMES_HOME/.skills_prompt_snapshot.json`, keyed on the skill files' manifest (`:1077-1130, 1394-1456`); a skill
created mid-session appears in the next session's prompt (or after a compaction rebuild).

**Tools**: `skills_list`, `skill_view` (read), `skill_manage` (write: `operations` array with `create` (full
`SKILL.md` text with YAML frontmatter, optional `category`), `patch`, file writes, delete/archive...,
`tools/skill_manager_tool.py:877-930`). New skills land in `HERMES_HOME/skills/` (or `skills.create_dir`); existing
ones are edited in place. Every view/patch updates `skills/.usage.json` (`tools/skill_usage.py:48-52`), which the
curator reads.

**One-shot rules** (`agent/oneshot_footprint.py`): 0.22.6 keeps `skill_manage` offered in `chat -q` runs (0.22.1
removed it and told the model "do not create or edit skills: this is a one-shot run"); it drops the `clarify` toolset
and the mid-turn steering note. So in 0.22.6 a Terminal-Bench run may author skills, and `SKILLS_GUIDANCE` ("When you
work out a non-trivial workflow, record it with skill_manage for future reuse.") is in the prompt.

**Curator** (`agent/curator.py`): a gateway housekeeping chore every 60 s (`gateway/run.py:4351-4355, 4516`) that
runs at most once per `curator.interval_hours` (168). The first observation only seeds
`skills/.curator_state` and defers a full interval (`should_run_now`, `:160-179`). A run is deterministic (marks
agent-created skills stale after 14 unused days, archives to `skills/.archive/` after 30; pinned and bundled
essentials exempt); the LLM consolidation pass is off by default (`DEFAULT_CONSOLIDATE = False`, `:34`). In a series
spanning more than a week of wall-clock time it can move unused agent-created skills out of the index.

## session_search

`tools/session_search_tool.py`: FTS5 search and reads over `state.db` (all sessions of the profile: messages,
including rows soft-archived by compaction). **No model call** ("No LLM calls — every shape returns actual DB
messages", `:1-9`). Shapes: discovery (`query`), scroll (`session_id` + `around_message_id`), read (`session_id`;
message bodies capped at 2,000 chars), browse (no args). Sessions with source `kanban`, `subagent`, `tool` are hidden,
`cron` demoted (`:19-32`); a Harbor run's session has source `oneshot`, so earlier trials' sessions would be fully
searchable if `state.db` were carried. Available when `state.db`'s directory exists (`:653-659`), i.e. always.
Compaction summaries point the model at it (`## Context Recovery`, see `compaction.md`).

## Automatic review and other side calls

| Mechanism | What it would send | In a Harbor `chat -q` trial |
|---|---|---|
| Background memory/skill review (`agent/background_review.py`): after a turn, a forked agent replays the conversation with the parent's system prompt and tools and asks whether to save memory or patch skills; memory review every `memory.nudge_interval` (10) user turns, skill review after `skills.creation_nudge_interval` (10) tool iterations (`agent/turn_context.py:765-774`, `agent/turn_finalizer.py:862-875`) | one or more full-size requests to the main model after the turn | **off**: `load_background_review_settings()` returns disabled when `finite_turn_required()` is true (`background_review.py:228-251`); the CLI marks `-q` admissions `finite: true` (`hermes_cli/gateway_agent.py:695-696`, `cli_agent_setup_mixin.py:761`). Same in 0.22.1 |
| Curator consolidation fork | aux requests | off by default, and deferred a week on a fresh home |
| External memory provider extraction | provider calls | no provider configured |
| `session_search` | none | — |

So with memory enabled the only extra wire traffic is the model's own `memory`/`skill_manage` calls (ordinary tool
calls inside the main thread). The skill counter `_iters_since_skill` still counts (`agent/turn_iteration_prep.py:
166-167`) but never spawns anything in a finite turn.

## What lives in HERMES_HOME

| Path | Content | Carry between trials? |
|---|---|---|
| `config.yaml` | written fresh by Harbor each trial | no (Harbor overwrites it) |
| `memories/MEMORY.md`, `USER.md` (+ `.lock`) | built-in memory | **yes**, for a memory series |
| `skills/` incl. `.bundled_manifest`, `.usage.json`, `.curator_state`, `.archive/`, agent-created skills | skills | **yes** (the whole directory, so the manifest keeps user edits safe) |
| `state.db` (+ `-wal`, `-shm`) | sessions, messages, FTS, per-session compaction state, usage anchor | optional: only for `session_search` across trials (see risks) |
| `sessions/` | agent logs (`agent.logs_dir`, `agent_init.py:1103`) | no |
| `.skills_prompt_snapshot.json` | skills index cache | no (rebuilt) |
| `context_length_cache.yaml`, `cache/endpoint_model_metadata.json`, `cache/local_endpoint_probes.json` | window and `/models` caches keyed by base URL | **no**: they change which probes are sent (the recording proxy's per-trial URL makes them miss anyway) |
| `profiles/`, logs, gateway pid/lock files | runtime | no |

## Carrying memory between Harbor trials

**What Harbor 0.27.0 does each trial** (`hermes.py`): install (`install.sh --skip-setup --branch <version>`, then
`mkdir -p $HERMES_HOME/{sessions,skills,memories}` with `HERMES_HOME=/tmp/hermes`, `:287-302`); write
`/tmp/hermes/config.yaml` with `cat >` (overwritten every run, memory disabled, `:669-679`); optionally copy Harbor
skills into `/tmp/hermes/skills/` (`cp -r <skills_dir>/* /tmp/hermes/skills/ || true`, `:402-410`); run
`hermes --yolo chat -q "$HERMES_INSTRUCTION" -Q --model ... --provider ...` with `HERMES_HOME=/tmp/hermes`
(`:644-735`); export the session with `hermes sessions export ... --source oneshot` (`:736-760`). The container is
deleted afterwards (unless `delete: false`).

**What must change** (a wrapper subclass, like pi's `mouseion_pi.py`):

1. Config: `memory.memory_enabled: true` (and `user_profile_enabled: true` if the user profile is wanted) in
   `_build_config_yaml`. Leave `background_review` alone: it can't run in `-q` anyway.
2. Restore before the run, save after it. Two ways:
   - **Bind mounts** (Harbor 0.27.0 supports `--mounts '[{"type": "bind", "source": "<host dir>", "target":
     "/tmp/hermes/memories"}]'` and the same for `/tmp/hermes/skills`, `harbor/cli/jobs.py:992-1001`,
     `models/trial/config.py:237-240`). Simple, but the store is shared live: run the series with `-n 1`, and the
     container user must be able to write the host directory.
   - **Copy in/out** in the wrapper: upload a tarball of `memories/` and `skills/` into `/tmp/hermes/` after install
     and before the run; after the run (and after `sessions export`) copy them to `/logs/agent/hermes-home-out/` so
     Harbor collects them; the next trial starts from the previous trial's output. This keeps a per-trial snapshot of
     the state each trial started with, which a replay needs (the memory blocks and skills index are part of the
     first request; the replay can also take them from the recorded request).
3. Keep `HERMES_HOME=/tmp/hermes` and the profile `default` in every trial: the prompt's profile line names
   `/tmp/hermes/profiles/<name>/` (`agent/system_prompt.py:373-410`), so a different home changes bytes.
4. Optional: carry `state.db` (copy, never mount the single file: SQLite WAL files sit beside it) for cross-trial
   `session_search`. The gateway writes it and, when started by the CLI, exits only after 600 s idle
   (`gateway/run_idle_exit.py:32`); copy after `hermes sessions export` returns, or stop the gateway first.

**Risks**

- **Answer leakage**: carried skills, memory or `state.db` from an earlier trial of the same task hand the model the
  solution (`session_search` finds the earlier session verbatim). Under the board's rule that counts as a fail; a
  memory series should use distinct tasks, and should decide deliberately whether `state.db` travels.
- **Bundled-skill sync** runs at every start: carry `skills/.bundled_manifest` with `skills/`, or Hermes can't tell
  user-modified bundled skills from stale copies (it keeps same-named ones and re-adds missing ones). Harbor's own
  skills copy (`cp -r ... /tmp/hermes/skills/`) overwrites same-named files.
- **Prompt growth**: every created skill adds an index row; every memory entry adds to the frozen blocks (capped at
  2,200 + 1,375 chars). The first request grows across the series (expected, but it moves the compaction point only
  slightly).
- **Curator**: after a week of wall-clock time unused agent-created skills go stale (14 days) and are archived (30
  days), changing the index; `curator.enabled: false` in the wrapper's config avoids that.
- **Threat scan**: entries matching injection patterns are blocked from the prompt (placeholder text instead).
- **Memory only grows if the model writes it**: with background review off in `-q` mode, the store fills only from
  the model's own `memory`/`skill_manage` calls. Whether GLM or Nemotron does that unprompted in Terminal-Bench tasks
  is an empirical question for phase 4.

## 0.22.1 → 0.22.6

- `skill_manage` offered in one-shot runs (0.22.1 hid it and said "do not create or edit skills: this is a one-shot
  run with no later session to reuse them"); `clarify` disabled in one-shot runs (new).
- `memory` tool schema: 0.22.1 advertised both the single-op fields (`action`, `content`, `old_text`, `new_text`) and
  `operations`, `required: ["target"]`; 0.22.6 advertises only `operations`, `required: ["target", "operations"]`
  (the handler still accepts the old shape). `skill_manage` similarly moved to an operations-only schema.
- Memory guidance text, store limits, prompt block format and the finite-turn review gate unchanged.

## Not verified

- Hermes running with memory enabled under Harbor (the blocks were rendered from the store class, not from a live
  session); whether the gateway agent loads the store from `/tmp/hermes/memories` exactly when the session is created
  (source says at agent construction).
- The board's 0.22.1 prompt has no `session_search` guidance sentence, which by the same code means `session_search`
  was absent from its tools; why (a failed `check_fn` in the gateway process?) is not resolved. The 0.22.6 tool list
  is in `tools-0.22.6.json`.
- How often models write memory or skills in one-shot Terminal-Bench runs.
- `--mounts` behaviour with Harbor's Docker environment and the container's default user (permissions).
