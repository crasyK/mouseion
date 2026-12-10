# browser-use 1.0.12: prompt assembly

The first request carries three messages before any history: two `system` messages and the task.

## 1. The system prompt (`system-prompt-1.0.12.txt`, 6,460 characters for the recorded setup)

Pydantic AI's `instructions` of the agent `build_agent` makes (`agent/loop.py`), joined by Pydantic AI with "\n":

1. `prompt.SYSTEM_PROMPT` (6,285 characters, fixed): the REPL, the browser-harness primitives (`new_tab`,
   `goto_url`, `js`, `cdp`, `click_at_xy`, `type_text`, `screenshot`, …), how to work, `report_issue`, evidence rules,
   how to finish (`finish_from_repl`, `finish`).
2. `Agent._build`'s extra instructions, `'\n'.join(filter(None, [...]))` of:
   - the browser line: `LOCAL_PROMPT` for a browser browser-use launched itself (`Browser('chromium')`: "Files the
     browser downloads land in downloads/ in the workspace; downloads() -> [{'name', 'size'}] lists the files it
     finished: check it instead of clicking a download again."); `CLOUD_PROMPT` + the captcha line for the cloud
     browser; nothing for an attached one;
   - `SEARCH_PROMPT` with `web_search=True` (off by default);
   - the domain restrictions' text (empty without `allowed_domains` / `prohibited_domains`);
   - `extend_system_message`, redacted with the run's secrets.

   In the rebuild: `prompt: SYSTEM + "\n" + LOCAL + ${EXTRA}`, where the host value `EXTRA` is "" or "\n" + the
   extension (`run.values_from` reads it back from a recording's first request).
3. `mode='ultrafast'` adds `AX_PROMPT` (the `bu` page-state helpers); not in the recorded mode.

No date, no OS, no model name, no cwd in the system prompt: it is the same for every run of this setup.

## 2. The workspace message (`workspace-message-1.0.12.txt`)

A second `system` message from an `@agent.instructions` function (`loop.py` `workspace`, "bu-pi src/agent.ts:275"):

```
Workspace directory (JSON string): <json.dumps(str(workspace.resolve()))>. The REPL working directory starts here. Save
deliverables inside this directory; files outside it are not delivered. Use relative paths or the exact workspace
value, not a guessed parent directory.
```

plus "\n\n" + `secrets_prompt(secrets)` when the run has secrets (none here). Pydantic AI sends each instructions
part as its own system message when one is dynamic (a function), so the static prompt and this one stay apart.
`json.dumps` escapes non-ASCII (`é`); the rebuild's `${WORKSPACE:json}` keeps it raw (NOTES.md gap 1: the same
bytes only for an ASCII path, as `/out/workspace`).

## 3. The task

`{"role": "user", "content": task}`, the string as given to `Agent(task, …)` (redaction applies only with secrets).
No wrapper text, no date.

## Host values in the rebuild

| Value | From | In |
|---|---|---|
| `WORKSPACE` | `str(agent.workspace.resolve())` | the workspace message (`session_start` hook, `message: {role: system}`) |
| `EXTRA` | the extra instructions (above) | the prompt's tail |
