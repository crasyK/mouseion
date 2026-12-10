# Code Puppy 0.0.971: tool results

From the `tools`, `shapes`, `subagent`, `compact` captures and the source (`code_puppy/tools/*.py`, pydantic-ai
2.64.0 `messages.py`/`tool_manager.py`, pydantic-ai-harness 0.64.0 `tool_output_limits`, plugins
`destructive_command_guard`, `force_push_guard`, `emoji_filter`).

## 1. Shape

Each call gets `{"role":"tool","tool_call_id":"<id>","content":"<text>"}`. Code Puppy's tools return pydantic models
(or dicts); pydantic-ai writes the content as `pydantic_core.to_json(return_value)`: compact, fields in the model's
declaration order, `null` for `None`, floats as Python repr, non-ASCII raw. A plain string return goes as is.

| Tool | Content seen |
|---|---|
| `list_files` | `{"content":"DIRECTORY LISTING: <abs dir> (recursive=False)\nnotes.txt (24 B)\n\nSummary: 0 directories, 1 files (24 B total)","error":null}`; listing over 20,000 characters is cut with a notice (`_LIST_FILES_CONTEXT_LIMIT`) |
| `read_file` | `{"content":"hello world\nsecond line\n","num_tokens":6,"error":null}` (`num_tokens` = `len(content)//4`); missing file: `{"content":"File <abs path> does not exist","num_tokens":0,"error":"File <abs path> does not exist"}`; over 10,000 estimated tokens: `content:null`, `error:"The file is massive, greater than 10,000 tokens which is dangerous to read entirely. Please read this file in chunks."` |
| `grep` | `{"matches":[{"file_path":"<abs>","line_number":1,"line_content":"hello world","is_context":false}],"error":null,"truncated":false}` (ripgrep; ≤ 200 context rows) |
| `shell` | `{"success":true,"command":"…","error":"","stdout":"hello\n1\n2\n3","stderr":"","exit_code":0,"execution_time":0.10083651542663574,"timeout":false,"user_interrupted":false,"user_feedback":null,"background":false,"log_file":null,"pid":null}` |
| `shell`, exit ≠ 0 | `success:false`, `error:"The process didn't exit cleanly! If the user_interrupted flag is true,\n                please stop all execution and ask the user for clarification!"` (16 spaces of source indentation kept), `stderr:"err"`, `exit_code:3` |
| `replace_in_file` | `{"success":true,"path":"<abs>","message":"Replacements applied.","changed":true}` |
| `invoke_agent` | `{"response":"<sub-agent's final text>","agent_name":"planning-agent","session_id":"planning-agent-session-<6 hex>","model_name":"openai/kit.glm-5.3-flash","error":null}` |
| `list_agents` | `{"agents":[{"name","display_name","description"}…×8],"error":null}` |

Host values in results: absolute paths (working directory), `execution_time` (a float from `time.time()`
differences), sub-agent session ids (random), spill handles (below). Replay takes them from the recording.

## 2. Shell output caps

`command_runner.py`: each output line is cut at 256 characters plus `... [truncated]`; `stdout` and `stderr` keep the
**last 256 lines** each, joined with `\n` (trailing newline dropped). `seq 1 40000` came back as `39745 … 40000`
with no marker. Default timeout 60 s (the tool's parameter); `command_timeout_seconds` (270) for the inactivity
timer. Background commands (`background:true`) return at once with `log_file` and `pid`.

Blocked commands: with stdin not a TTY (Harbor's `</dev/null`), `destructive_command_guard` **hard-blocks** (no
prompt) `rm -rf /`, `rm -rf ~`, `git reset --hard`, `git clean -f…`, `git checkout -- .`, `git push --mirror`,
`DROP TABLE` through `psql/mysql/sqlite3 -c`, `docker system prune -af`, among others; `force_push_guard` blocks
force pushes. The result is `{"success":false,"command":"…","error":"🛑 Destructive command blocked! Detected <name>
in command:\n  <cmd>\n  <description>\n\nThis operation could cause irreversible data loss.\nIf you *really* need to
run this, use the exact command directly\nin your terminal (outside code puppy) after double-checking the
target.","stdout":null,"stderr":null,"exit_code":null,"execution_time":null,"timeout":false,…,"user_feedback":
"Destructive command detected: <name> — <description>",…}`. `disable_dangerous_command_guard = true` in `puppy.cfg`
turns both guards off; Harbor doesn't set it. (Terminal-Bench's `fix-git` invites `git reset --hard`.)

`emoji_filter` (on by default) strips emoji from `content`/`new_str`/`payload` and the shell command **before the
tool runs**, and from streamed text; the write-back (`request-assembly.md` §4) then carries the stripped arguments.

## 3. Spill over 10,000 characters

pydantic-ai-harness `ToolOutputLimits(bands=[Band(over=10_000, action=Spill(then=Truncate()))])`
(`tool_output_limit_chars`, default 10,000): the stringified return is stored under
`~/.code_puppy/tool_output_spill/<run uuid7>/<tool_call_id>.0` and the content becomes

```text
[Tool output too large (30,645 chars); stored to handle '<uuid7>/<call id>.0'. Read it with read_tool_result(handle='<uuid7>/<call id>.0', offset=0, limit=200, from_end=False, pattern=None).]
<first 500 characters of the JSON text>
...[29,645 chars omitted]...
<last 500 characters>
```

(thousands separators in both counts). `read_tool_result(handle, offset, limit ≤ cap, from_end, pattern)` reads lines
of the stored text. The handle's UUIDv7 is per run: a host value.

## 4. Errors the model sees

- **Validation errors** (pydantic, lax mode): the call does not run; content `{"error":[{"type":"missing","loc":
  ["file_path"],"msg":"Field required","input":{"start_line":1}}]}`; also `dict_type` ("Input should be an
  object", input the parsed array), `json_invalid` ("Invalid JSON: expected ident at line 1 column 2", input the
  raw text), `extra_forbidden` ("Extra inputs are not permitted", input the value). Compact, no `url`/`ctx` keys.
- **Unknown tool:** `{"error":"Unknown tool name: 'bash'. Available tools: 'activate_skill', 'browse_skill_namespace',
  'create_file', …, 'shell'"}` (all 17 names sorted, `repr`-quoted).
- **Tool exceptions** become pydantic-ai retries; Code Puppy's own tools mostly return error fields instead.
- **Retry budget:** `Agent(retries=3)`: each tool name may fail 3 steps in a row; the 4th failing step raises
  `UnexpectedModelBehavior("Tool 'x' exceeded max retries count of 3 …")` and ends the run (counts reset when the
  tool succeeds).
- **Hook blocks** (Claude-Code-style hooks from `.claude/settings.json`, plugin `claude_code_hooks`):
  `ERROR: 🚫 Hook blocked this tool call: <reason>\n\nThe hook policy prevented this tool from running. …` — only if
  the task's directory carries such hooks.
