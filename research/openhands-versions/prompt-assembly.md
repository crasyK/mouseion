# OpenHands SDK 1.64.1: how the prompt is built

Sources (relative to `software-agent-sdk` at `v1.64.1`): `openhands-sdk/openhands/sdk/agent/base.py`
(`static_system_message`, `_resolved_template_kwargs`, `_build_prompt_context`, `_load_soul_md`),
`agent/agent.py` (`model_post_init`: `llm_security_analyzer=True`), `context/prompts/presets.py`,
`context/prompts/sections/static.py` and `dynamic.py`, `context/agent_context.py`, `llm/utils/model_prompt_spec.py`;
Harbor's `openhands_sdk_runner.py`. Checked against requests made by that code (`README.md`, Drivers). Texts are MIT
(notice in `README.md`).

## 1. What Harbor's runner builds

```python
llm = LLM(api_mode="chat", model=$LLM_MODEL, base_url=$LLM_BASE_URL, api_key=$LLM_API_KEY, reasoning_effort=$LLM_REASONING_EFFORT)
agent = Agent(llm=llm, tools=[Tool("terminal"), Tool("file_editor"), Tool("task_tracker")],
              agent_context=AgentContext(skills=<SKILL.md files found under $SKILL_PATHS>))
conversation = Conversation(agent=agent, workspace=os.getcwd())
conversation.send_message(<instruction>); conversation.run()
```

No `system_prompt`, `system_prompt_filename` (default `system_prompt.j2`, a sentinel for the `DEFAULT` preset),
`system_prompt_kwargs`, condenser, critic, MCP config or security analyzer. `include_default_tools` adds `finish`
(`ThinkTool` is not included by default).

## 2. The system message: two text parts

The SDK sends **one system message whose content is a list of two text parts**:

1. **Static** (`static_system_message`): `create_registry(PromptPreset.DEFAULT).build(ctx).static`, the sections
   below joined by `"\n\n"`. `system-prompt-1.64.1.txt` is the exact text (15,851 characters) for Linux, no
   persona, no `SOUL.md`.
2. **Dynamic** (`get_dynamic_context`): `<CURRENT_DATETIME>\nThe current date and time is: <local time,
   YYYY-MM-DDTHH:MM>\n</CURRENT_DATETIME>` (`system-prompt-1.64.1-dynamic.txt`), preceded by `<REPO_CONTEXT>…
   </REPO_CONTEXT>` when skills are loaded (§4), and by secrets/memory/project blocks that Harbor never sets.

The split exists for prompt caching (the static part is shared across conversations); for a model without prompt
caching no `cache_control` is added.

### Sections of the static part (DEFAULT preset, in order)

| Section | Tag | Guard / host value |
|---|---|---|
| `PersonaSection` | — | only with a persona (none) |
| `SoulSection` | `<SOUL>` | `~/.openhands/SOUL.md` (under `OH_PERSISTENCE_DIR` if set) replaces the default identity "You are OpenHands agent, a helpful AI assistant that can interact with a computer to solve tasks." (checked: scenario `ctx`) |
| `RoleSection` | `<ROLE>` | — |
| `MemorySection` | `<MEMORY>` | the text names `AGENTS.md` as persistent memory; a different text when `memory_enabled` (an `AgentContext` with `load_memory`; off) |
| `EfficiencySection`, `FileSystemSection`, `CodeQualitySection`, `VersionControlSection`, `PullRequestsSection`, `ProblemSolvingSection` (`<PROBLEM_SOLVING_WORKFLOW>`), `SelfDocumentationSection` | — | fixed text |
| `SecuritySection` | `<SECURITY>` | the built-in policy (`security_policy_filename` default) |
| `SecurityRiskAssessmentSection` | `<SECURITY_RISK_ASSESSMENT>` | guard `llm_security_analyzer`, which `Agent` always sets; tiers from `cli_mode`, which defaults to **true** in this section (the "CLI" LOW/MEDIUM/HIGH wording) |
| `ToolGuidanceSection` | — | only if a loaded tool has `prompt_guidance` (none of the four) |
| `ExternalServicesSection`, `EnvironmentSetupSection`, `TroubleshootingSection`, `ProcessManagementSection` | — | fixed |
| `ModelSpecificSection` | `<IMPORTANT>` | only when `get_model_prompt_spec` finds a family (Claude, Gemini, GPT-5 variants); none for `kit.glm-5.3-flash` |

Every section body goes through `_refine(body, ctx.platform)`, which adapts shell wording to the platform (the
Windows/PowerShell variant differs); a Linux container gives the file's text. So the static part has **no other host
values**: no working directory, user, OS version or model name.

## 3. The user message

The task, exactly as Harbor wrote it to `/installed-agent/instruction.txt` (`--instruction-file`), as one text part:
`{"content":[{"type":"text","text":"<task>"}],"role":"user"}`. No wrapper, no environment block, no reminder.
(Keyword-triggered knowledge skills would add `<EXTRA_INFO>` parts here; Harbor's skills are always-on, so they go
into the system message instead.)

## 4. Skills, SOUL and repository files

- Harbor's runner loads `SKILL.md` from immediate subdirectories of `~/.openhands-sdk/skills`, `~/.claude/skills`,
  `~/.codex/skills`, `~/.agents/skills`, `~/.goose/skills`, `~/.gemini/skills`, `~/.factory/skills`,
  `~/.opencode/skill` as `Skill(trigger=None)`: always active, rendered in the dynamic part as `<REPO_CONTEXT>` with
  an `<UNTRUSTED_CONTENT>` warning and `[BEGIN context from [<dir name>]] … [END Context]` (scenario `ctx`). In a
  Terminal-Bench container these directories are empty: no block.
- `AGENTS.md` and `.openhands/microagents/` **in the workspace are not loaded** (that is the agent server's /
  `load_project_skills` path, which the runner does not call); the prompt still tells the model about `AGENTS.md`.

## 5. Tools in the prompt

`tools-1.64.1.json`. The `file_editor` description ends with `Your current working directory is: ${CWD}\nWhen
exploring project structure, start with this directory instead of the root filesystem.`: the workspace path is a host
value in a tool description. `summary` is added to every tool's parameters and `security_risk` (enum `UNKNOWN`,
`LOW`, `MEDIUM`, `HIGH`) to every tool except `finish`, both before the tool's own properties; the terminal's description says "Soft timeout: Commands pause for confirmation after 10 seconds" while
its `timeout` parameter says 30 seconds (both as shipped).

## 6. What changes between requests

Nothing in the system message or tools: both are fixed at conversation start (the datetime is taken once, when the
`AgentContext` is created; all 10 requests of `loop` carry the same minute). The message list grows by the
assistant message and its tool messages each step (`request-assembly.md` §3); there is no per-request re-rendering.
