# Codex 0.162.1: how the prompt is assembled

Source paths relative to `codex-rs/` at `rust-v0.162.1`. Everything below was checked against the captures
(`README.md`, driver) unless marked "source only".

## 1. No `instructions` field: the prompt is the first input item

`ModelClient::build_responses_request` (`core/src/client.rs`) never sets the Responses `instructions` field. It
prepends the base instructions to `input` as a `developer` message (`BaseInstructionsFragment`, content kind
`model.base_instructions`) with the id `msg_` + UUIDv5(namespace = UUIDv5(OID, thread id), name = the text). The id
is the same on every request of a thread and differs between threads.

## 2. The base instructions (`system-prompt-0.162.1.txt`, 16,979 characters)

`kit.glm-5.3-flash` is not in Codex's bundled catalog (`models-manager/models.json`) and Codex fetches no catalog for
an API key with a base URL (`side-calls.md`), so `get_model_info` falls back to `model_info_from_slug`
(`models-manager/src/model_info.rs`), logs "Unknown model … fallback model metadata" and shows the warning
"Model metadata for `kit.glm-5.3-flash` not found. Defaulting to fallback metadata; this can degrade performance and
cause issues." as the first `--json` event. The fallback's `instructions_template` is `models-manager/prompt.md`
(20,751 bytes).

Because `update_plan` is off by default and no `model_catalog_json` is configured, Codex strips the plan-tool
guidance from Codex-owned prompt text (`Session::get_prompt_base_instructions`, `core/src/session/mod.rs`;
`prompts/src/update_plan_instructions.rs` `without_update_plan_instructions`): the whole `## Planning` section (with
its examples) and any `## \`update_plan\``, `## Plan tool`, `## Plan Mode vs update_plan tool` sections, a
"Progress visibility:" pair and bullets starting "- Use the plan tool " or "- If you create a checklist or task list,".
20,751 → 16,979 characters. **A `model_catalog_json` turns this stripping off** (the condition requires
`model_catalog.is_none()`), which is why the board's catalog entry carries the already-stripped prompt
(`hlb/data/codex-unknown-model-prompt.md`).

The text has no host values. It mentions an `apply_patch` tool that the fallback metadata never offers
(`apply_patch_tool_type: None`) and approval modes; it asks for preambles before tool calls and short final
answers. Its personality section stays (`personality` is unset).

## 3. The item order of a first request

| # | Role | Content parts (content kind) | Host values |
|---|---|---|---|
| 0 | `developer` | base instructions (`model.base_instructions`) | id from the thread id |
| 1 | `developer` | `<skills_instructions>…</skills_instructions>` (`host_skills.instructions`); `<permissions instructions>…</permissions instructions>` (`permissions.instructions`) | `${CODEX_HOME}` in the skill root; id `msg_<UUIDv7>` |
| 2 | `user` | [`# AGENTS.md instructions for ${CWD}…` if an AGENTS.md applies]; `<environment_context>…</environment_context>` (`environments.environment_context`) | cwd, shell, date, timezone, workspace root; id |
| 3 | `user` | the task text (`user.text`), `\r\n` and `\r` normalised to `\n` | id |

`first-messages-0.162.1.txt` has items 1–3 with placeholders. With the built-in `openai` provider each item also
carries `internal_chat_message_metadata_passthrough` (`turn_id`, `create_time` as a float of Unix seconds,
`content_item_kinds`); for any other provider it is removed (`clear_internal_chat_message_metadata_passthrough`).

### Item 1: skills and permissions

- **Skills** (`core-skills`, `core/src/context/*`): the four system skills Codex installs into
  `$CODEX_HOME/skills/.system/` on every start (`imagegen`, `openai-docs`, `skill-creator`, `skill-installer`), with
  their front-matter descriptions, in name order as captured, paths shortened to `r0/<name>/SKILL.md` with a "Skill
  roots" table. Under Harbor `${CODEX_HOME}` is `/installed-agent/codex-home`. Skills Harbor's `skills_dir` option
  copies to `$HOME/.agents/skills` would join the list (not exercised); Harbor's Terminal-Bench runs pass none.
- **Permissions** (`prompts/src/permissions_instructions.rs`, `prompts/templates/permissions/`): with
  `--dangerously-bypass-approvals-and-sandbox` the sandbox text is `danger_full_access.md` ("`sandbox_mode` is
  `danger-full-access`: No filesystem sandboxing - all commands are permitted. Network access is enabled.") and the
  approval text `never.md` ("Approval policy is currently never. Do not provide the `sandbox_permissions` for any
  reason, commands will be rejected.").

### Item 2: environment context

`core/src/context/environment_context.rs`, rendered as:

```text
<environment_context>
  <cwd>${CWD}</cwd>
  <shell>${SHELL_NAME}</shell>
  <current_date>${DATE}</current_date>
  <timezone>${TZ}</timezone>
  <filesystem><workspace_roots><root>${CWD}</root></workspace_roots><permission_profile type="disabled"><file_system type="unrestricted" /></permission_profile></filesystem>
</environment_context>
```

`${SHELL_NAME}` is the user's shell's short name (`bash` here, from `$SHELL`/passwd); `${DATE}` is local
`YYYY-MM-DD`; `${TZ}` the IANA zone (`Etc/UTC` in a container without `TZ`). The workspace root is the cwd (no git
root lookup changes it: a `git init`ed cwd gave the same text). No OS, kernel, git status or file listing.

**AGENTS.md** (`core/src/agents_md*.rs`, `core/src/context/user_instructions.rs`): files from the project root down
to the cwd (and `$CODEX_HOME/AGENTS.md`) become a first content part of the same user message:
`# AGENTS.md instructions for ${DIR}\n\n<INSTRUCTIONS>\n${TEXT}\n</INSTRUCTIONS>` (checked with a test file).
Terminal-Bench task images normally have none.

## 4. What changes the prompt

| Setting or state | Effect |
|---|---|
| provider (built-in `openai` vs custom) | per-item `internal_chat_message_metadata_passthrough` (built-in only) |
| `model_catalog_json` | the plan sections are no longer stripped from the base prompt; the catalog's prompt is used as given |
| model known to the catalog | another base prompt and tool set altogether (e.g. `apply_patch`) |
| `personality = "none"` | the "# Personality" section is cut (`strip_personality_section`) |
| `$CODEX_HOME` | the skill root path |
| cwd, `$SHELL`, date, `TZ`, AGENTS.md | item 2 |
| `web_search`, `features.multi_agent`, goals | tools only (`tools-*.json`), not the prompt text |
| compaction | the initial context (items 1–2) is re-emitted inside the replacement history (`compaction.md`) |

Later turns of the same thread re-send items 0–3 unchanged; the environment context is re-emitted only when it
changes (a new date, a new cwd), as a new user item (source only: `core/src/session/world_state.rs`).
