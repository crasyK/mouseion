# OpenHands SDK 1.64.1: tool results

Sources: `openhands-tools/openhands/tools/terminal/` (`definition.py`, `terminal/terminal_session.py`, `constants.py`,
`metadata.py`), `file_editor/` (`editor.py`, `exceptions.py`, `definition.py`), `task_tracker/definition.py`,
`openhands-sdk/openhands/sdk/tool/schema.py`, `utils/truncate.py`, `agent/agent.py`, `agent/utils.py`,
`conversation/stuck_detector.py`. Texts observed in scenarios `loop`, `args`, `errors` (`README.md`); `${CWD}` is
the workspace.

## 1. Envelope

A tool message is `{"content":[parts],"role":"tool","tool_call_id":…,"name":<tool>}`. An observation with
`is_error` gets a first part `"[An error occurred during execution.]\n"` (`ERROR_MESSAGE_HEADER`) and the message as a
second part. Agent-level errors (unknown tool, validation, broken JSON) are `AgentErrorEvent`s: one part with the
error text.

## 2. `terminal`

Each command runs in a persistent bash session (tmux pane pool if `tmux -V` works, else a subprocess PTY; Harbor's
install adds no tmux). The shell's PS1 prints a JSON block between `\n###PS1JSON###\n` and `\n###PS1END###` that the
session parses for exit code, working directory, interpreter. The text sent:

```text
<prefix><output><suffix>
[Current working directory: <cwd>]
[Python interpreter: <path>]          (only if set)
[Command finished with exit code <n>]  (not for -1)
```

- `<suffix>` = `\n[The command completed with exit code <n>.]` (with `CTRL+<X> was sent.` for special keys); soft
  timeouts end with exit code -1 and the text "You may wait longer to see additional output by sending empty command
  '', send other commands to interact with the current process, send keys ("C-c", "C-z", "C-d") to interrupt/kill the
  previous command before sending your new command, or use the timeout parameter in terminal for future commands."
  after 30 s without new output (`NO_CHANGE_TIMEOUT_SECONDS`) or the call's `timeout`.
- `<prefix>`: `[Previous command outputs are truncated. Showing the last <n> lines of the output below.]\n` when the
  scrollback (10,000 lines, `HISTORY_LIMIT`) lost the command's start (`seq 1 40000` → "the last 10040 lines").
- The subprocess backend's output keeps bash's bracketed-paste codes: `ESC[?2004l` before the output and
  `\nESC[?2004h` after it (observed in every terminal result; JSON `\u001b[?2004l`). The tmux backend may differ (not
  checked).
- Then `maybe_truncate(…, 30000)`: over 30,000 characters the middle is replaced by `<response clipped><NOTE>Due to
  the max output limit, only part of the full response has been shown to you.</NOTE>` (head gets the extra
  character); with a save directory (none under Harbor) the notice names a file with the full output.
- `reset=true`, `is_input=true` and special keys have their own texts in `terminal_session.py`.

## 3. `file_editor`

- `view` file: ``Here's the result of running `cat -n` on <path>:\n`` + lines numbered `%6d\t` (+ `\n`).
- `view` directory: `Here's the files and directories up to 2 levels deep in <path>, excluding hidden items:\n<path>/\n<path>/hello.py\n…`.
- `create`: `File created successfully at: <path>`.
- `str_replace`: `The file <path> has been edited. Here's the result of running `cat -n` on a snippet of <path>:\n<numbered lines>\nReview the changes and make sure they are as expected. Edit the file again if necessary.`
- Errors (two parts, §1): `No replacement was performed, old_str `<s>` did not appear verbatim in <path>.`;
  `Invalid `path` parameter: <path>. File already exists at: <path>. Cannot overwrite files using command `create`.`;
  `Invalid `path` parameter: <path>. The path <path> does not exist. Please provide a valid path.`;
  `Invalid `path` parameter: hello.py. The path should be an absolute path. Maybe you meant <cwd>/hello.py?`; more in
  `editor.py`/`exceptions.py` (multiple matches, binary files, `undo_edit` without history, …). Long views are cut with
  `<response clipped>` (the description's "truncated and marked with `<response clipped>`").

## 4. `task_tracker` and `finish`

`plan` → `Task list has been updated with <n> item(s).`; `view` with no list → `No task list found. Use the "plan"
command to create one.`; `finish` ends the run (its observation is not sent).

## 5. Agent-level errors

| Case | Tool message text | Argument text kept |
|---|---|---|
| unknown tool (after aliases) | `Tool '<name>' not found. Available: ['terminal', 'file_editor', 'task_tracker', 'finish']` | raw |
| JSON that does not parse | `Error validating tool '<name>': <json error>. Arguments: unparseable JSON` (e.g. `Expecting ',' delimiter: line 1 column 22 (char 21)`) | replaced by the marker object (`request-assembly.md` §3) |
| pydantic validation | `Error validating tool '<name>': <pydantic message, with "For further information visit https://errors.pydantic.dev/2.14/v/missing">. Parameters provided: ['command']` | raw |

The pydantic message embeds pydantic's version in a URL (2.14 here: a dependency-version host value).

## 6. Repairs and aliases before validation (`parse_tool_call_arguments`, `normalize_tool_call`, `fix_malformed_tool_arguments`)

- JSON that fails is retried after escaping raw control characters (`sanitize_json_control_chars`); a non-object
  becomes `{}`; typos of `security_risk` (`security_rort`, `securtiy_risk`, `security_riks`) are renamed.
- Names: `bash`, `command`, `execute`, `execute_bash` → `terminal`; `str_replace`, `str_replace_editor` →
  `file_editor` (`command` inferred from `old_str` → `str_replace`, `insert_line` → `insert`, `file_text` → `create`,
  `path` → `view`); `git`, `reset` → `terminal` with the name prefixed to `command`; a name with an XML tail
  (`str_replace </parameter`) cut to its identifier; unknown `grep` → a `terminal` grep command; an argument-less
  `find`, `git`, `ls`, `pwd` → that command in `terminal`.
- Values: a list/object parameter sent as a JSON string is decoded; a string parameter sent as an array of strings is
  joined.
- `security_risk` and `summary` are taken out before the action is built (the risk is recorded; with no analyzer and
  the default confirmation policy nothing waits for confirmation).

All of this changes what goes back as the call's name and argument text (`request-assembly.md` §3).

## 7. Text that is not a tool result

The reasoning-only nudge, the stuck-detector nudges and the content-filter note are user messages (§5 of
`request-assembly.md`), unwrapped.
