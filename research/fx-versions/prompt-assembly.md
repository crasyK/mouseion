# fx 0.0.16: prompt assembly

From the 0.0.16 binary's own first request (offline) and the board trial's resumed session; sources at tag `v0.0.16`:
`src/builtins/system_prompt.md` (base prompt), `src/builtins/context.zig` (project rules, turn context, runtime notes),
`src/core/mcp/model_catalog.zig` (MCP list), `src/core/agent/runtime/orchestrator.zig` (language control),
`src/builtins/tools.zig` (tool and web-search texts).

## 1. The eight messages of request 1

| # | Role | Content | Host values |
|---|---|---|---|
| 1 | system | the base prompt, `system-prompt-0.0.16.txt` (6,249 chars: "# Identity and context", "# Workspace behavior", …) | none |
| 2 | system | the `web_search` guidance ("Search the current public web for a query …"), the tool's description, sent as an instruction because the tool is not a function tool on this route | none |
| 3 | system | `<project-instructions-guidance>…</project-instructions-guidance>` + a blank line + `<project-rules-omitted from="." reason="workspace is not below home" />` | the rules line depends on cwd vs `$HOME` (§3) |
| 4 | system | "Configured MCP servers visible to this model turn are listed below. …" + `<mcp_servers>\n  <none />\n</mcp_servers>` + newline | MCP config (none under Harbor) |
| 5 | system | `<fx-turn-context>` block + "Runtime context: this is a noninteractive run without live question UI; …" | §2 |
| 6 | system | "Runtime context: permission mode is full access. fx permission policy is disabled. …" | permission mode (`--yolo`) |
| 7 | system | `<response_language_control>\nUse the response language requested by the current external human. …\n</response_language_control>` | none |
| 8 | user | the instruction exactly as passed (`fx ask … -- <task>`): no wrapper, no trimming; Terminal-Bench's texts end with `\n` and keep it | the task |

Texts: `first-messages-0.0.16.txt`. They are separate messages, never merged; in the session log, 5 and 6 are stored
as one `runtime_context` item of the turn (two strings), 1–4 and 7 are rebuilt per request. `fx ask --system TEXT`
would replace message 1 only.

## 2. The turn context (message 5)

```text
<fx-turn-context>
workspace_root: ${CWD}
current_directory: ${CWD}
operating_system: Linux ${KERNEL_RELEASE}
shell_path: /bin/bash
date_utc: ${DATE_UTC}
home_directory: ${HOME}
git_worktree: unknown
</fx-turn-context>
Runtime context: this is a noninteractive run without live question UI; …
```

| Value | Source | In a Harbor trial |
|---|---|---|
| `workspace_root`, `current_directory` | cwd (workspace root discovery) | `/app` |
| `operating_system` | `uname` sysname + release | `Linux <kernel release>`: the board's sandbox `6.12.113-138.209.amzn2023.x86_64`; on our PC the WSL2 kernel |
| `shell_path` | `$SHELL`, else `/bin/bash` (`/bin/bash` with no `SHELL` in the env, offline and on the board) | `/bin/bash` |
| `date_utc` | UTC date at turn start | the run's |
| `home_directory` | `$HOME` | `/root` |
| `git_worktree` | git state | `unknown` without a repo; other values in a git workspace (not tested) |

Stored with the turn and replayed verbatim on later requests; if any value changes mid-session, fx appends an
`<fx-context-update>` block (with a fresh `<fx-turn-context>` and the runtime notes) to the next user message or tool
result instead of rewriting message 5.

## 3. Project rules (message 3)

fx reads AGENTS.md-style rules only from folders below `$HOME`; with the workspace `/app` and `$HOME=/root` it writes
`<project-rules-omitted from="." reason="workspace is not below home" />` and loads nothing (same offline, where the
scratch workspace was not below the scratch home either). A folder's AGENTS.md reached later by a tool is appended to
that step's last tool result as `<scoped-rules from="…" scope="…">` (`context.zig`). Global `~/.fx/AGENTS.md` would be
read if present (not under Harbor).

## 4. What varies

cwd and home, kernel release, UTC date, shell, git state, permission mode (message 6 differs for `--auto`), MCP
servers, the task. Model name, effort and window do not enter the texts.
