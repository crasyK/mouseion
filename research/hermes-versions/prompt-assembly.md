# Hermes Agent 0.22.6: system prompt assembly

Source: tag `v0.22.6`, `agent/system_prompt.py` (assembly), `agent/prompt_builder.py` (texts and builders),
`agent/coding_context.py` (coding posture), `agent/oneshot_footprint.py` (one-shot rules), `tools/env_probe.py`
(toolchain line), `tui_gateway/agent_factory.py` (how the gateway builds the agent). Line numbers are the tag's.

## 1. How the files were rendered, and how far that is verified

The prompt is built inside the gateway daemon (`harbor.md` §4). It was rendered offline by calling
`build_system_prompt(agent)` (`agent/system_prompt.py:804-813`) on a stand-in agent object carrying the attributes the
builders read (platform `cli`, the model, provider `custom`, `valid_tool_names` from the rendered tool list, memory
off, the config defaults for every guidance gate, the one-shot flag), with `HERMES_HOME` set to a scratch home holding
Harbor's `config.yaml` and the bundled skills synced by `sync_skills()`, the gateway's session flags
(`HERMES_GATEWAY_SESSION=1`, `HERMES_EXEC_ASK=1`, `HERMES_INTERACTIVE=1`, `tui_gateway/server.py:961-963`), the
one-shot marker, and `HERMES_SESSION_PLATFORM=cli`, with all non-Unix sockets blocked.

**Check against ground truth.** The same method applied to tag `v0.22.1` with the board's config reproduces the board
trial's stored `system_prompt` (`data/board-samples/…/regex-log__jqWymMe/agent/hermes-session.jsonl`, 15,591 chars)
**byte for byte** after substituting the trial's host values (kernel, date, toolchain line, `/tmp/hermes`, `/root`,
`/app`). The one input that had to be inferred is the session platform: without it the skills index also lists
`teams-meeting-pipeline` (gated to `[teams, cron]`), which the board's prompt does not; so the gateway binds a platform
at prompt-build time and the render binds `cli`.

Files:

- `system-prompt-0.22.6.txt`: the Harbor case (cwd without a code workspace, as Terminal-Bench's `regex-log`).
- `system-prompt-0.22.6-coding-workspace.txt`: the same with the coding posture (cwd is a git repo with a `Makefile`).
- `system-prompt-0.22.1.txt`: the board's recorded 0.22.1 prompt with the same placeholders.
- `system-prompt.diff`: 0.22.1 → 0.22.6.

Placeholders (each file ends with one newline that is not part of the prompt):

| Placeholder | Harbor / Terminal-Bench value | Source |
|---|---|---|
| `${PYTHON_TOOLCHAIN_LINE}` | e.g. `Python toolchain: python3=3.14.7 (no pip module), pip→python3.14.` (board); the whole paragraph is absent when the environment is "clean" | `tools/env_probe.py:128-170` |
| `${DATE}`, `${TIMEZONE}` | e.g. `Monday, November 09, 2026`, `UTC, UTC+00:00` | `_timestamp_line`, `agent/system_prompt.py:495-519` |
| `${MODEL}` | Harbor's model id, e.g. `kit.glm-5.3-flash` | same |
| `${KERNEL_RELEASE}` | `platform.release()` of the container host | `_local_host_hints`, `agent/prompt_builder.py:905-934` |
| `${HOME}` | `/root` | same |
| `${CWD}` | `/app` (the task's workdir) | same; `resolve_agent_cwd()` |
| `/tmp/hermes` | Harbor's `HERMES_HOME`, written literally | profile line and scratch dir |

## 2. Order and sources

Three tiers joined with `"\n\n"` (`build_system_prompt_parts`, `agent/system_prompt.py:738-801`); inside each tier the
non-empty parts are stripped and joined with `"\n\n"` (`_join_tier`, `:733-735`). Present in the Harbor render: ✔.

**Stable tier**

| # | Part | Condition | Source | Harbor |
|---|---|---|---|---|
| 1 | Identity: `SOUL.md` from `HERMES_HOME`, else `DEFAULT_AGENT_IDENTITY` | SOUL.md is seeded on first start with the same text (`hermes_cli/default_soul.py`) | `_identity_parts` `:550-556`; `prompt_builder.py:160-169, 1512-1560` | ✔ |
| 2 | Hermes help pointer: `HERMES_AGENT_HELP_GUIDANCE` (with `skill_view(name='hermes-agent')`) if `skill_view` is loaded and the index lists `hermes-agent`, else the no-skills variant | | `prompt_builder.py:171-193` | ✔ skills variant |
| 3 | `# Finishing the job` (`TASK_COMPLETION_GUIDANCE`) | any tools; `agent.task_completion_guidance` (default true) | `:383-409` | ✔ |
| 4 | `# Parallel tool calls` (`PARALLEL_TOOL_CALL_GUIDANCE`) | any tools; `agent.parallel_tool_call_guidance` | `:411-431` | ✔ |
| 5 | Tool guidance, one paragraph: memory guidance if `memory` loaded, `SESSION_SEARCH_GUIDANCE` if `session_search` loaded, `SKILLS_GUIDANCE` if `skill_manage` loaded, Kanban guidance for dispatcher workers | | `_tool_guidance_block` `:274-298` | ✔ only `When you work out a non-trivial workflow, record it with skill_manage for future reuse.` (memory is off; `session_search` is deferred behind `tool_search`, so it is not in `valid_tool_names`) |
| 6 | `## Mid-turn user steering` (`STEER_CHANNEL_NOTE`) | any tools and **not** one-shot | `_guidance_parts` `:559-587`; `prompt_builder.py:595-612` | ✘ (one-shot) |
| 7 | `# Tool-use enforcement` | `agent.tool_use_enforcement: auto` and the model id contains one of `gpt codex gemini gemma grok glm qwen deepseek muse` | `:344-374` | ✔ for GLM |
| 8 | Google operational guidance | 7 and a gemini/gemma model | | ✘ |
| 9 | `# Execution discipline` (`execution_guidance_text`, lines dropped when their tools are absent) | `agent.execution_guidance: auto` and the model matches `EXECUTION_GUIDANCE_MODELS` (gpt/codex/grok/deepseek/kimi/qwen/glm/minimax/mimo/mistral/muse) | `:376-381, 433-534` | ✔ for GLM |
| 10 | Alibaba identity line | provider `alibaba` | `:590-601` | ✘ |
| 11 | `skills.auto_load` skill bodies | configured | `_auto_load_parts` `:317-341` | ✘ |
| 12 | Coding brief (`CODING_AGENT_GUIDANCE` + the model family's edit-format line; the `todo_list` sentence only if `todo_list` is loaded) | coding posture (§3) | `agent/coding_context.py:84-131, 336-361` | ✘ in `regex-log` |
| 13 | Without a workspace snapshot, these close the stable tier: operator `agent.coding_instructions`, the **toolchain line** (`agent.environment_probe`, local backend, only when something is off), Bot Mode protocol (only a "Bot Chat" session), the **platform hint** (`PLATFORM_HINTS["cli"]`, with `platform_hints.cli` overrides) | | `_post_workspace_parts` `:700-714`; `prompt_builder.py:663-678` | ✔ toolchain (if any) + CLI hint |

**Context tier** (`:559-570`)

| # | Part | Condition | Harbor |
|---|---|---|---|
| 14 | Caller `system_message` | not used by the gateway | ✘ |
| 15 | `# Project Context` with the first project-context type found in the cwd: `.hermes.md`/`HERMES.md` (walking up to the git root) → `AGENTS.override.md`/`AGENTS.md`/`agents.md` chain (git root → cwd) → `CLAUDE.md`/`claude.md` (cwd) → `.cursorrules` + `.cursor/rules/*.mdc` (cwd); each `## <name>` section threat-scanned and capped at `max(20,000, 0.06 × window × chars-per-token)` chars (≤ 500,000), 70% head / 20% tail | file exists in the task's cwd | `prompt_builder.py:1033-1062, 1574-1755`; `_context_files_part` `:717-730` | ✘ unless the task ships one |
| 16 | With a workspace snapshot: the snapshot (`Workspace (snapshot at session start — re-check with \`git\` before acting on it):` + root, branch, status, three recent commits, project manifests, verify commands, context files), then the parts of row 13 | coding posture | `coding_context.py:538-600` | see `system-prompt-0.22.6-coding-workspace.txt` |

**Volatile tier** (`:571-588`)

| # | Part | Condition | Harbor |
|---|---|---|---|
| 17 | Skills index: one-shot header `## Skills` + `Scan the skills below …` + `<available_skills>` (categories sorted; skills sorted; a one-skill category becomes a single top-level row; no category descriptions) | a skills tool is loaded | ✔ 38 skills (§4) |
| 18 | Memory blocks (`MEMORY.md`, `USER.md`), then an external memory provider block | memory enabled | ✘ (`memory.md` renders them) |
| 19 | Plugin prompt sections | plugins | ✘ |
| 20 | Profile line: `Active Hermes profile: default. Other profiles (if any) live under /tmp/hermes/profiles/<name>/. …` | always | ✔ |
| 21 | `Conversation started: <date> (<zone>)`, then `Model:`, `Provider:`, `Platform:` lines (`Session ID:` only with `pass_session_id`); a rebuild on a later day adds `Today's date (as of the last context rebuild): …` | always | ✔ |
| 22 | `# Hermes runtime environment` block: `Host:`, `User home directory:`, `Current working directory:`, `Scratch directory: /tmp/hermes/cache/scratch (TMPDIR points here; …)`, optional Bot Screen line, WSL hint, `HERMES_ENVIRONMENT_HINT`/`agent.environment_hint`, closed by `<!-- End Hermes runtime environment -->` | local terminal backend (a remote backend gets a backend probe instead) | ✔ |

## 3. What varies with config and environment

- **Coding posture** (`agent.coding_context: auto`, `_detect_profile`, `coding_context.py:262-280`): on platform
  `cli`, the posture is on when the cwd or one of its six nearest ancestors (not `$HOME`, not the temp root) holds a
  project marker (`pyproject.toml setup.py setup.cfg requirements.txt package.json tsconfig.json deno.json Cargo.toml
  go.mod pom.xml build.gradle build.gradle.kts Gemfile composer.json mix.exs pubspec.yaml CMakeLists.txt Makefile
  Dockerfile AGENTS.md CLAUDE.md .cursorrules`), or when the cwd is inside a git repo (not rooted at `$HOME`) whose
  top two levels contain a source file (`.py .js .ts .go .rs .c .sh .sql …`, `_CODE_EXTENSIONS`). It then adds the
  coding brief to the stable tier and the workspace snapshot to the context tier, and moves the toolchain line and CLI
  hint after the snapshot. **This depends on each task's `/app`**: e.g. a task that ships a git repo with code
  (likely `fix-git`) or a `Makefile`/`requirements.txt` gets the posture; `regex-log` did not on the board. The
  snapshot is taken once per session (git probe at the first build) and replayed on rebuilds.
- **Toolchain line**: probes `python3`, `python`, `python3 -m pip`, `pip --version`, PEP 668 and `uv` in the
  container; empty (no paragraph) when python3 has pip, no mismatch, and not PEP 668 without uv.
- **Tool-dependent text**: rows 2, 5, 9 and the coding brief's `todo_list` sentence read `valid_tool_names`, which
  excludes the six deferred tools. Enabling memory adds the memory guidance (row 5) and memory blocks (row 18).
- **Model-dependent text**: rows 7-9 and the edit-format line (`replace` family for glm/qwen/deepseek/kimi/…,
  `patch` for gpt/codex) key on substrings of the model id.
- **Skills index**: from `HERMES_HOME/skills` after the bundled-skill sync; filtered by OS (`platforms:`),
  `environments:` tags, `requires_apps`, `metadata.hermes.requires_toolsets`/`requires_tools`/`fallback_for_*`, and
  `session_platforms` against the session platform; the last two make it depend on the tool list and platform
  binding (`prompt_builder.py:1131-1188, 1367-1460`). Harbor's optional skills copy would add rows.
- **Paths**: `HERMES_HOME` appears in the profile line and the scratch directory; `HOME` and the cwd in the runtime
  block.
- **Date**: the start date is pinned per session; the clock zone comes from `hermes_time` (container TZ).

## 4. The skills index in the Harbor render

44 bundled skills are synced; 38 are listed: the four `apple/*` skills are macOS-only, `teams-meeting-pipeline` is
gated to `[teams, cron]` sessions, and `devops/sdlc-review` requires the `kanban` toolset. (In 0.22.1 the board's
index listed 52 of 58 with category descriptions; 0.22.6 dropped 15 bundled skills, added `microsoft-office`, and
renders categories without descriptions.)

## 5. The tool list behind `valid_tool_names` (and `tools-0.22.6.json`)

Rendered with the gateway's own selection: `_load_enabled_toolsets("cli")` (`tui_gateway/agent_factory.py:393-443`,
called through the bound server module) → `session_disabled_toolsets(None, "cli", oneshot=True)` (adds `onboarding`,
`catalog`, `clarify`; `toolsets.py:455-466`) → `model_tools.get_tool_definitions` (`model_tools.py:212-252,
493-534`: selection, `check_fn`s, dynamic schema rewrites, schema sanitising, tool-search assembly) →
`agent_tool_surface` (one-shot `delegate_task` variant, `toolsets.py:476-486`), as `_load_tools` does
(`agent/agent_init.py:1011-1050`). Result: 16 tools sorted by name, then `tool_search`, `tool_describe`, `tool_call`;
33,751 bytes as compact JSON.

Entries whose presence or text depends on the container (rendered on the homeserver, Python 3.14, no API keys):

| Tool | Why it is there / what decides its text | Expected in a Harbor container |
|---|---|---|
| `browser_exec` | `browser-harness` is a core dependency (`browser_use_cli.py:275-277`); description header depends on Lightpanda and on whether the main model counts as vision-capable (text-only header here: no `supports_vision`) | same, unless Lightpanda is installed |
| `vision_analyze` | native vision fast path **or** an auxiliary vision route (`vision_tools.py:947-953`); here via the auxiliary route | probably the same (same config); not verified |
| `web_search`, `web_extract` | keyless Parallel free tier (`web_tools.py:141-155, 479-509`) | same |
| `text_to_speech` | default provider passes `check_tts_requirements` or installs on first use; `output_path` description names `HERMES_HOME` (`/tmp/hermes/audio_cache/<timestamp>.mp3`) | same |
| `manage_connections` | service-gated lambda, true here | not verified |
| `cronjob_manage` (deferred) | `HERMES_INTERACTIVE`/`HERMES_GATEWAY_SESSION` set by the gateway at `session.create` | listed in `tool_search`'s catalog |
| `memory` | check fails with memory disabled | absent |
| `image_generate`, `computer_use`, `browser_cdp`, `browser_dialog`, `kanban_*` | no key / no display / no CDP browser / not a kanban worker | absent |

Caveat from the 0.22.1 check (`request-assembly.md` §4): the same method left a few-dozen-byte difference in the
tool schemas against the board's requests, so one environment-dependent description above may differ in a real
container.

## 6. Frozen at session start vs changing

- Built once at the first request of the session and cached on the agent (`agent._cached_system_prompt`); persisted
  to `state.db` (`sessions.system_prompt_hash` → `system_prompts`), with the tool array pinned by hash
  (`sessions.tool_names`).
- Rebuilt only after a compaction (`invalidate_system_prompt`, `:816-834`: memory reloaded from disk, plugin sections
  re-rendered), so memory written during a run reaches the prompt only after a compaction or in the next session
  (`memory.md`). The workspace snapshot and `skills.auto_load` are replayed from the first build; the date line can
  gain the "as of" sentence on a later day.
- Per-turn variable text never goes into the system prompt: notes ride the user message (`api_content` sidecar,
  `request-assembly.md` §3).

## 7. 0.22.1 → 0.22.6 (from `system-prompt.diff`)

1. Help pointer reworded (`You run on Hermes Agent (by Nous Research). When the user needs help …` → `For help with
   Hermes Agent itself — …`).
2. `## Mid-turn user steering` dropped for one-shot runs.
3. `When you work out a non-trivial workflow, record it with skill_manage for future reuse.` added: 0.22.6 keeps
   `skill_manage` in one-shot runs (0.22.1 removed it, `prune_oneshot_tools`).
4. CLI hint: the cron delivery sentences moved into `cronjob_manage`'s description.
5. One-shot `## Skills` header: `, and do not create or edit skills: this is a one-shot run with no later session to
   reuse them` removed.
6. Skills index: category descriptions removed, one-skill categories collapsed to a row, 15 bundled skills fewer
   (`opencode`, `design-md`, `gif-search`, `songsee`, `airtable`, `box`, `docx`, `notion`, `powerpoint`, `xlsx`,
   `llm-wiki`, `hermes-agent-skill-authoring`, `inspecting-hermes-desktop-dom`, `node-inspect-debugger`,
   `python-debugpy`), one added (`microsoft-office`).

Unchanged: identity text, `# Finishing the job`, `# Parallel tool calls`, `# Tool-use enforcement`,
`# Execution discipline`, profile line, timestamp block, runtime block. Length: 15,591 → about 12,100 characters
(Harbor case, depending on host values).

## 8. Not verified

- The Harbor container's actual host values and toolchain line, and which Terminal-Bench tasks trigger the coding
  posture (their `/app` contents were not inspected).
- Where the gateway binds the session platform that hides `teams-meeting-pipeline` (inferred from the 0.22.1 match).
- The environment-dependent tool entries listed in §5.
