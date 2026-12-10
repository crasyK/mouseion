# little-coder 1.20.0: prompt assembly (Terminal-Bench)

## System message

pi's `--system-prompt /opt/little-coder/AGENTS.md` replaces pi's default prompt. With `--no-context-files` and
nothing appended, pi's `buildSystemPrompt` for a custom prompt adds only `"\nCurrent working directory: <cwd>"`
(no date in 0.83's custom-prompt branch). The cwd is pi's own (`/work` in the controller container), not the task
container's `/app`. The message's role is `developer` (pi-ai's openai-completions for a model with `reasoning: true`).
Text as sent: `system-prompt-1.20.0.txt` (7750 characters). The rebuild's `harness.yaml` carries AGENTS.md byte for
byte (`checks/build_yaml.py`) and `${CWD}`.

## First user turn

1. The adapter's prompt (`little_coder_agent.py`), one user message, content as text parts:
   ```
   You are solving a Terminal-Bench 2.0 task inside a Linux container.
   The ONLY way to interact with the container is the ShellSession tool; its cwd persists between calls (tracked by the adapter).
   Default working directory is /app.
   File tools like Read/Write/Edit are NOT available — use shell commands (cat, sed -i, heredoc 'cat > file <<EOF') through ShellSession instead.

   TASK:
   <instruction>

   When the task is complete, stop calling tools and say 'done'.
   ```
2. `before_agent_start` extensions may each add a **custom message** (`display: false`), which pi sends as a user
   message of its own after the prompt, in extension load order:
   - **knowledge-inject**: entries from `skills/knowledge/*.md` and `skills/protocols/*.md` (front matter:
     `keywords`, `token_cost`); each keyword scores against the lower-cased prompt (a phrase 2, a word 1, word
     boundaries); entries scoring at least 2, best first, while their `token_cost` fits a budget of 200; rendered
     `"\n\n## Algorithm Reference\n"` + `"\n### <topic>\n<body>\n"` each. Entries whose topic the system prompt
     already contains, and protocols for tools not allowed, are skipped. Fired in 3 of the 11 recordings (the Backtracking entry each time).
   - **skill-inject**: tool cards (`skills/tools/*.md`) are picked by the tools named in recent turns; on the first
     prompt there are none, and with only the shell tools nothing qualifies. Its research directive (a prompt that
     reads like online research) is the only possible text; it never fired.
3. Both are modelled as `user_prompt` `add_context` hooks with `wrap: false` (`lc_knowledge`, `lc_skills`), the
   entries vendored under `harnesses/little-coder/1.20.0/skills/` (Apache-2.0, LICENSE and NOTICE kept).

## Later user-role messages

- **Steer** (quality-monitor, `deliverAs: "steer"`): after the tool results of the turn that tripped it, before the
  next request. Texts: the repeated-call correction ("You just made the exact same tool call as your previous
  turn. …") and the empty-reply correction.
- **Follow-ups**, delivered one at a time where the loop would stop: output-parser's nudge back to native tool
  calls, finalize-warn (queued at the 36th turn_start), thinking-budget's "think less" message after an abort.
