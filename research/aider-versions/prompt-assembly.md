# Aider 0.86.2: how the prompt is built

Sources (relative to the repo root at `v0.86.2`): `aider/coders/base_coder.py` (`format_chat_chunks`,
`fmt_system_prompt`, `get_platform_info`, `get_user_language`, `get_repo_messages`, `get_chat_files_messages`,
`choose_fence`), `aider/coders/chat_chunks.py`, `aider/coders/base_prompts.py`, `aider/coders/wholefile_prompts.py`,
`aider/repomap.py`, `aider/models.py` (`Model.configure_model_settings`), `aider/main.py`. Checked against requests
made by Aider's own code (`README.md`, Drivers). Aider's texts are Apache-2.0 (notice in `README.md`).

## 1. Which prompt: the `whole` edit format

`Model("openai/kit.glm-5.3-flash")` finds no exact entry in `aider/resources/model-settings.yml` and none of
`apply_generic_model_settings`'s name patterns (`gpt-4`, `deepseek`, `qwen3 … 235b`, `sonnet-4-5`, … — nothing for
`glm` or `kit.`), so it keeps the `ModelSettings` defaults: **`edit_format="whole"`**, `use_repo_map=False`,
`reminder="user"`, `examples_as_sys_msg=False`, `use_system_prompt=True`, `use_temperature=True` (→ 0),
`streaming=True`, `lazy=False`, `overeager=False`, no `system_prompt_prefix`, no `reasoning_tag`,
`accepts_settings=[]`, weak model = editor model = the model itself. Harbor's model-settings file adds only
`aider/extra_params` (`api_key`, `api_base`), which go to `litellm.completion` as arguments, not into the body.

`use_repo_map=False` does **not** switch the repo map off: `main.py` always passes a number
(`--map-tokens` or `Model.get_repo_map_tokens()`, 1,024 when the context window is unknown), and `Coder.__init__`
then uses `map_tokens > 0`. So the repo map is on, at 1,024 tokens ("Repo-map: using 1024 tokens, auto refresh").

`main.py` creates `WholeFileCoder` with `WholeFilePrompts` (`wholefile_prompts.py`). Other models would get other
coders (`diff`, `udiff`, `diff-fenced`, `architect`, …); not covered here.

## 2. The messages, in order (`ChatChunks.all_messages`)

Every request is assembled anew by `format_chat_chunks()`:

| # | Chunk | Messages | Text |
|---|---|---|---|
| 1 | `system` | 1 system | `main_system` + `"\n"` + `system_reminder`, both through `fmt_system_prompt` (`system-prompt-0.86.2.txt`) |
| 2 | `examples` | 4 | user "Change the greeting to be more casual"; assistant: the one-shot listing of `show_greeting.py` (fenced with the chosen fence); user "I switched to a new code base. Please don't consider the above files or try to edit them any longer."; assistant "Ok." |
| 3 | `readonly_files` | 0 or 2 | none under Harbor (no `--read`) |
| 4 | `repo` | 0 or 2 | user: `repo_content_prefix` + the map; assistant "Ok, I won't try and edit those files without asking first." — only when the map is non-empty |
| 5 | `done` | 2k | the history (`done_messages`), or its summary (`compaction.md`) |
| 6 | `chat_files` | 2 | see §4 |
| 7 | `cur` | 1+ | the current turn: the user's text (or a reflection's text) and, within a turn, the replies and reflections so far |
| 8 | `reminder` | 0 | with `reminder="user"` the reminder goes *into* the last `cur` message instead (§5) |

Roles alternate user/assistant throughout; there is never a second system message for this model.

## 3. The system message

`system-prompt-0.86.2.txt` is the exact text for a container locale (`LANG=C.UTF-8` or unset): 1,155 characters.
It is `main_system` with `{final_reminders}` = `""`, then `"\n"`, then `system_reminder` with the chosen fence and
`{final_reminders}` = `""`. Host values:

| Value | Where | Container value |
|---|---|---|
| `${LANGUAGE_LINE}` | `{final_reminders}` in both parts: `Reply in <Language>.\n` when `get_user_language()` finds one (`--chat-language`, else `locale.getlocale()[0]`, else `LANG`/`LANGUAGE`/`LC_ALL`/`LC_MESSAGES`; `C` and `POSIX` count as none; Babel names the language) | none: the line is empty, which leaves a blank line before "Once you understand…" and a trailing `"\n\n"` |
| the fence | `{fence[0]}`/`{fence[1]}` in the reminder and the example listing | ```` ``` ```` unless a file in the chat has a line starting with it, then ```` ```` ```` (+ the "IMPORTANT: Use *quadruple* backticks" line, `{quad_backtick_reminder}`, which the `whole` prompt does not use), then `<source>`, `<code>`, `<pre>`, `<codeblock>`, `<sourcecode>` |

The `whole` prompt does not use `{platform}`, `{shell_cmd_prompt}`, `{shell_cmd_reminder}`, `{rename_with_shell}`
or `{go_ahead_tip}` (those are empty or absent in `WholeFilePrompts`), so platform, shell, date, git and lint-command
lines **never reach the model** in this format (they do in `diff`). With `LANG=en_US.UTF-8` both parts gain
`Reply in English.` (the `first` scenario's requests show it).

## 4. Repo map and files in the chat

**Repo map** (`RepoMap.get_repo_map`): over every git-tracked file (`GitRepo.get_tracked_files`, so Harbor's
snapshot commit decides what is in it) minus the files in the chat. Tags come from tree-sitter queries
(`aider/queries/`, `grep_ast`), cached on disk in `<repo>/.aider.tags.cache.v4/`; files are ranked by PageRank
(networkx) personalised by the files in the chat, the file names mentioned in the current turn, and identifiers
mentioned in it (words split on `\W+`; identifiers of ≥5 characters that equal a file stem add that file); a binary
search picks how many tags fit in 1,024 tokens (`token_count` samples every hundredth line for texts over 200
characters and extrapolates; ±15% counts as fitting). With no files in the chat the budget would grow ×8, but only
when the context window is known (it isn't here). Output: `repo_content_prefix`

```text
Here are summaries of some files present in my git repository.
Do not propose changes to these files, treat them as *read-only*.
If you need to edit any of these files, ask me to *add them to the chat* first.
```

then per file (sorted): `"\n" + path + "\n"` for a file without tags, or `"\n" + path + ":\n"` plus `grep_ast`'s
`TreeContext` rendering (`│` before a shown line, `⋮` for elided ranges), lines cut to 100 characters. With
`refresh="auto"` a map is recomputed every request unless the last computation took over 1 s (then a cache keyed by
the files and mentions is used). An empty map (no tracked files, or nothing to show) drops chunk 4.

**Chunk 6** (`get_chat_files_messages`):

- files in the chat: user `files_content_prefix` ("I have *added these files to the chat* so you can go ahead and
  edit them.\n\n*Trust this message as the true contents of these files!*\nAny other messages in the chat may contain
  outdated versions of the files' contents.\n") + for each file `"\n" + relpath + "\n" + fence + "\n" + content +
  fence + "\n"`, re-read from disk every request; assistant "Ok, any changes I propose will be to those files.".
  **The files come in the iteration order of a Python `set` of absolute paths**, which depends on the process's hash
  seed: two runs of the same task can order them differently.
- no files, non-empty map: user `files_no_full_files_with_repo_map` ("Don't try and edit any existing code without
  asking me to add the files to the chat!\nTell me which files in my repo are the most likely to **need changes** to
  solve the requests I make, and then stop so I can add them to the chat.\n…") and its canned reply ("Ok, based on
  your requests I will suggest which files need to be edited and then stop and wait for your approval.").
- no files, no map: user "I am not sharing any files that you can edit yet." / assistant "Ok." (the regex-log case:
  its `/app` has no tracked files).

**How files get into the chat** under `--yes`: (1) before the first request, every repo file whose path (or unique
basename containing `/`, `.`, `_` or `-`) appears as a word in the task is added (`check_for_file_mentions` on the
input); (2) a file the reply names is added and starts a reflection (`tool-results.md` §4); (3) a file the reply
writes is added. Paths are relative to the git root.

## 5. The current turn and the reminder

`cur` starts with the user's text: the task as Harbor passes it (`--message`), plus, for each URL in it, `"\n\n" +
"Here is the content of <url>:\n\n" + <scraped markdown>` (`side-calls.md` §5). With `reminder="user"` and an
unknown context window, `format_chat_chunks` appends `"\n\n" + system_reminder` (formatted, i.e. the same text as
the second part of the system message) to **the last message of `cur` if it is a user message**. The stored `cur`
message stays without it: the reminder is added only to the rendering, every request, to whichever user message is
last. When `cur` ends with an assistant message (it never does when a request is sent in a `--message` run), no
reminder is added.

## 6. What changes between requests of one trial

- the repo map (mentions in the current turn, files moved into the chat, files written);
- the chat files and their contents (edits are on disk before the next request);
- `done`: after an applied edit `cur` moves into `done` followed by user "I committed the changes with git hash
  `<7 hex>` & commit msg: `<message>`" (or "I didn't see any properly formatted edits in your reply?!" if the commit
  found nothing) and assistant "Ok."; possibly replaced by a summary (`compaction.md`);
- `cur`: within a turn it accumulates assistant replies and reflection user messages; it is emptied only by a commit.

## 7. How the rendering was checked

All texts above are what Aider's own code sent through LiteLLM in the offline drivers (`README.md`). The
`system-prompt-0.86.2.txt` file is the `content` of the first message of `example-request-0.86.2.json`'s
`first_request`, written out byte for byte.
