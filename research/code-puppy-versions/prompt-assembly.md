# Code Puppy 0.0.971: prompt assembly

Captured from the real program (`drivers/cp_run.sh`, scenarios `text`, `agentsmd`, `subagent`, `multiline`) and read
in the source (`code_puppy/agents/base_agent.py`, `agents/_builder.py`, `agents/agent_code_puppy.py`,
`model_utils.py`, `prompt_runner.py`, `command_line/attachments.py`, plugins `agent_skills`, `execution_environment`,
`namespace_skill_search`). Code Puppy is MIT ("Copyright (c) 2025 Mike Pfaffenberger"); texts below are quoted
under that notice.

## 1. One system message

pydantic-ai gets two **instruction** parts (`model_utils.static_then_runtime`): the static prompt, then a dynamic
part computed once per run. The `custom_openai` profile sets `openai_chat_supports_multiple_system_messages=False`, so
everything arrives as **one** `{"role":"system"}` message (`system-prompt-0.0.971.txt`, 3,913 characters with a
6-character id). No date, no working directory, no git state, no model name.

Static part, in order:

1. **The authored prompt** (`CodePuppyAgent.get_system_prompt`): persona with `puppy_name` and `owner_name` from
   `puppy.cfg` (Harbor writes `Puppy` and `User`), the rules, and the agency section. Headless runs force agency
   **`extreme`** (`config.get_agency_level`), whose rules add the "backgrounded process … Be as agentic as possible."
   line; the leading newline of the f-string is gone in the sent text.
2. **Puppy rules** (`load_puppy_rules`), when present, joined to (1) with `"\n"`: global `~/.code_puppy/AGENTS.md`
   (or `AGENT.md`, `agents.md`, `agent.md`), then project `.code_puppy/AGENTS.md` or `./AGENTS.md` (same four
   names), each cut at 10,000 characters with a notice (`agents_md_max_chars`), joined with `"\n\n"`. Seen:
   `…Be as agentic as possible.\n\n# Project rules\nUse tabs.\n\n\nWhen the user's…`. Terminal-Bench images rarely
   carry an AGENTS.md; the trial's `/app` decides.
3. **Skills paragraph** (`agent_skills` plugin, `get_model_system_prompt` hook): `"\n\n"` + an "## Available Skills"
   list (empty here: the namespace plugin hides individual skills) + the guidance sentence "When the user's question
   or task relates to a skill listed above, activate it with `activate_skill(name)` **before** answering …".

Dynamic part (`BaseAgent.get_runtime_system_prompt`): `"\n" + "\n".join(load_prompt fragments)`, then
`"\n" + "\n".join(runtime additions)`, then the identity:

4. `load_prompt` fragments from the plugins, in registration order. In a fresh Harbor home only two return text:
   - `execution_environment`: `\n\nExecution environment (local shell tool):\n- Operating system: Linux\n- Command
     shell: /bin/sh (subprocess shell=True)\n- Use POSIX sh-compatible syntax …` (OS from `platform.system()`; the
     shell is fixed for POSIX).
   - `namespace_skill_search`: `## Skill Namespaces\n4 skills available across 4 namespaces. …` listing `agents`
     (agent-creator), `code-puppy` (code-puppy-agent), `browser-testing` (qa-kitten), `web` (web-retriever): the
     skills the plugins install into `~/.code_puppy/plugin-skills` at start-up (`flux_bootstrap`), so the same in
     every fresh home. User skills in `~/.code_puppy/skills` would change the counts.
   - Silent unless configured: `file_permission_handler`, `puppy_kennel` (memory), `computer_use`, `herdr`,
     `jev_grep`, `pstack`.
5. **Runtime additions:** headless `-p` wraps the run in `temporary_system_prompt_addition(_HEADLESS_AUTONOMY_PROMPT)`:
   "This is an unattended, non-interactive run. Never ask for confirmation, approval, clarification, or manual
   verification, including through tools or MCP servers. …" (4 lines, hard-wrapped in the source).
6. **Identity:** `\n\nYour ID is \`code-puppy-<id>\`. Use this for any tasks which require identifying yourself such
   as claiming task ownership or coordination with other agents.` where `<id>` = the first 6 characters of a fresh
   `uuid4()` (`BaseAgent.__init__`): **random per run** (`${AGENT_ID6}` in the dump).

The exact joins seen between the parts: `…possible.` + `\n\n\nWhen the user's …in the query.` +
`\n\n\n\n\nExecution environment …invoked shells.` + `\n\n## Skill Namespaces …full instructions.` +
`\nThis is an unattended …final response.` + `\n\nYour ID is …`. The rebuild should carry the static text as one
constant with an AGENTS.md slot, and the dynamic tail as a second constant with the id slot.

The system prompt is built once per agent build and is the same on every request of the run (checked: all
requests of `tools` carry the identical system message).

## 2. GPT-5.6 guards and other model-dependent text

`_assemble_instructions` adds an `invoke_agent` guard and a shell-safety section for GPT-5.6+ model names only; the
`claude_code_oauth` plugin's `prepare_model_prompt` only for Claude Code OAuth models. Neither applies to
`kit.glm-5.3-flash`. The model name does change the **request settings** (`request-assembly.md` §2).

## 3. The first user message: Code Puppy rewrites the task

Harbor passes the instruction with `--prompt` (after `_neutralize_instruction`: an instruction starting with `!` or
`/` gets `Task request:\n` in front; otherwise unchanged). Code Puppy then sends **not the instruction but its
attachment-parsed rebuild** (`command_line/attachments.parse_prompt_attachments`, called by `resolve_user_prompt`):

1. The text is tokenized with `shlex.split(prompt, posix=True)`; if that raises (unbalanced quotes, e.g. an apostrophe
   in "Don't"), with `prompt.split()`.
2. Tokens that are existing image (`.png .jpg .jpeg .gif .bmp .webp .tiff`) or video files, or http(s) video URLs,
   become attachments and are removed from the text.
3. The remaining tokens are joined with single spaces and whitespace-collapsed again.

So **every newline and tab disappears**, and when shlex succeeds, quotes and backslashes are consumed. Seen
(`multiline`):

```text
sent by Harbor:  Line one with 'quotes' and "double".\n\n  Line two:\tpath /app/x.py and back\\slash $HOME.\n- item
sent to model:   Line one with quotes and double. Line two: path /app/x.py and backslash $HOME. - item
```

and with an apostrophe (shlex fails, plain split): `Fix the repo. Don't 'break' it: $HOME {braces} ü` arrives
unchanged because it had single spaces only. `$HOME` is never expanded (Harbor single-quotes it). The message is
`{"role":"user","content":"<text>"}`; with an attachment it would be a content list (text part + image part, images
resized by `normalize_image_bytes`). An instruction that is empty after the removals becomes "Describe the attached
files in detail."

Code Puppy also checks the parsed text for a leading `/` (slash command) and the raw prompt for a leading `!` (shell
pass-through, `is_shell_passthrough`): those never reach the model, which is why Harbor frames them.

## 4. Sub-agents

`invoke_agent(agent_name, prompt, session_id?, background?)` builds the named agent in-process. Its system message
has the same layout: that agent's own authored prompt (`planning-agent`: `system-prompt-0.0.971-planning-agent.txt`,
7.7 KB), the same skills paragraph and `load_prompt` fragments, **no** headless paragraph, its own identity
(`planning-agent-<6 hex>`), and a "## Sub-agent execution context (mandatory)" block naming the depth (1), the chain
(`main agent -> planning-agent`) and the depth cap (4). Its first user message is the `prompt` argument. Its tools are
its own list (`tools-0.0.971-planning-agent.json`: `list_files, read_file, grep, list_agents, invoke_agent,
list_or_search_skills, save_attachments_as_references, logfire_query, browse_skill_namespace, read_tool_result`).

## 5. Host values

| Value | Where | Source |
|---|---|---|
| `${AGENT_ID6}` | system prompt, last paragraph | `uuid4()[:6]`, per agent instance (main and each sub-agent) |
| AGENTS.md text | system prompt after the authored prompt | `~/.code_puppy/` and the working directory |
| skill counts / names | dynamic part | `~/.code_puppy/plugin-skills`, `~/.code_puppy/skills` |
| `Linux`, `/bin/sh` | dynamic part | `platform.system()`, fixed |
| `Puppy`, `User` | persona | `puppy.cfg` (Harbor's `_REQUIRED_CONFIG`) |
| the task | first user message | Harbor's instruction, rewritten (§3) |
| working directory | **not** in the prompt; in tool results (absolute paths) | `os.getcwd()` |
