# Prime Agent 0.10.5: how the system prompt is built

Source: `crates/pa-core/src/prompts/system_prompt.rs` (`system_prompt_breakdown`), `prompts/layers/*.md`,
`prompts/layers/model_prompts.toml`, `prompts/model_prompts.rs`. `prime-agent prompt [--model <sel>] [--json]` prints
the same assembly with a per-layer breakdown (run offline; its environment layer differs from a real session's only
in the conversation-log line). `system-prompt-0.10.5.txt` is the `developer` message of run `s1`, request 1.

## Shape

One message (role `developer`, see `request-assembly.md`), segments joined with `"\n\n"`:

| # | Segment | Source | Chars (`s1`) | Kind |
|---|---|---|---|---|
| 1 | core | `prompts/layers/core.md` | 16,952 | static: the `python_repl` harness, programmatic tools (`bash`, `rlm.*`, `agent_message`, …), harness messages |
| 2 | usage | `prompts/layers/usage.md` | 6,277 | static |
| 3 | opinionated | `prompts/layers/opinionated.md` | 2,385 | static |
| (4) | model-prompts | `model_prompts.toml` rules matching the model id (glob, case-insensitive, `*` not crossing `/`) | 0 here | static; `glm-5.3*` → `bash-over-subprocess.md` (370 chars). **`kit.glm-5.3-flash` does not match**, `glm-5.3-flash` would |
| 5 | packages | `packages_section()`: the 12 pre-installed kernel packages | 263 | dynamic |
| (6) | project-context | context files (`AGENTS.md`, `CLAUDE.md`) from cwd and ancestors, pi's format: `# Project Context\n\nProject-specific instructions and guidelines:\n\n## <abs path>\n\n<text>\n\n` | 0 here | dynamic |
| 7 | skills-inventory | `<available_skills>` with name, type, python import, description, **location (absolute path under the install dir)** of 10 visible bundled skills | 7,029 | dynamic |
| (8) | mcp-servers | generic MCP servers from settings | 0 | dynamic |
| 9 | environment | `Current date: YYYY-MM-DD` (UTC), `Working directory: <cwd>`, `Conversation log: <session file>`, image-input line | ~180 | dynamic |
| 10 | session-role | `Recursive agent depth: 0 (root)`, the no-daemon paragraph, `await bash(cmd)` waits at most 1 second, … | 548 | dynamic |
| (11) | appended-prompt | `--append-system-prompt` | 0 | dynamic |

`--system-prompt` replaces segments 1–3 and keeps the tail.

## Host values

| Where | Value | Placeholder |
|---|---|---|
| skills inventory | `<location>${INSTALL_DIR}/skills/<name>/SKILL.md</location>` × 10: the directory the release archive was unpacked to | `${INSTALL_DIR}` |
| environment | `Current date: ${DATE}` (UTC) | `${DATE}` |
| environment | `Working directory: ${CWD}` | `${CWD}` |
| environment | `Conversation log: ${HOME}/.prime/agent/sessions/${SESSION_ID}.jsonl` — **the session id (a fresh UUIDv7 per run) is in the system prompt** | `${HOME}`, `${SESSION_ID}` |
| environment | `Image input: this model cannot see images; …` (from the model's `input`) | config |
| project context | each context file's absolute path and text | run `r2` |

So no two runs share a system prompt byte for byte, even in the same folder: the session id differs.

## The first user messages

Two user messages before the first reply (`first-messages-0.10.5.txt`):

1. `[harness-digest]\n\nThe persistent memories produced across this session so far:\n\n<harness_state>…</harness_state>`
   (2.7k chars): the continual harness state (prompt notes, memories, skills, subagent specs, factory entries; local
   and global), the rules for `await refine.run()`, and counts; on a fresh home "No saved harness entries yet." A
   `custom` message (`customType: harness_digest`) rendered as a user message with one text part.
2. The task, one text part, as given.

pi 1.5.2 sends only the task.
