# Aider 0.86.2: what comes back to the model (there are no tool results)

Aider sends no tools, so there are no tool messages. After each reply Aider acts on the reply's text and tells the
model what happened in **plain user messages** (or not at all). Sources: `aider/coders/base_coder.py`
(`send_message`, `apply_updates`, `auto_commit`, `check_for_file_mentions`, `lint_edited`), `wholefile_coder.py`,
`base_prompts.py`, `prompts.py`, `linter.py`, `repo.py`, `commands.py` (`cmd_web`). Texts checked in the offline
drivers (`README.md`). Every message below gets the reminder appended at render time when it is the last user
message of a request (`prompt-assembly.md` §5).

## 1. Applying a `whole` reply

`WholeFileCoder.get_edits` scans the reply line by line. A line that starts with the opening (or closing) fence opens
a listing; the **previous line**, stripped of `*`, a trailing `:`, backticks and leading `#`, is the filename (over
250 characters → none). A path not in the chat whose basename is a chat file is cut to the basename. With no
filename: the last chat file mentioned as `` `name` `` in the prose, else the only chat file if there is exactly
one (so a bare fenced block **overwrites the single file in the chat**: scenario `malformed`), else
`ValueError("No filename provided before ``` in file listing")`. Later listings of the same file lose to earlier,
more reliable ones (block > saw > chat). Content is written as is (no trailing newline added).

Before writing, `allowed_to_edit`: a gitignored path is skipped (warning only, nothing told to the model); a new path
asks "Create new file?" (yes) and is `git add`ed; an existing path outside the chat asks "Allow edits to file that has
not been added to the chat?" (yes) and is added to the chat; a file in the chat with uncommitted changes is first
**dirty-committed** (a commit-message side request with the diff only, `side-calls.md` §1).

## 2. After an applied edit: the commit note

`auto_commit` commits the written files (`git commit`; by default the message gets the trailer
`Co-authored-by: aider (openai/kit.glm-5.3-flash) <aider@aider.chat>`, and with no git identity configured Aider sets
`Your Name <you@example.com>` in the repo first) and returns the note that
`move_back_cur_messages` appends to the history as a user message, followed by assistant "Ok.":

| Case | User message |
|---|---|
| committed | `I committed the changes with git hash <7 hex> & commit msg: <message>` |
| nothing to commit | `I didn't see any properly formatted edits in your reply?!` |
| no git repo | `I updated the files.` |
| git error | none (error printed) |

The hash depends on time and content (host value); the message is the side call's answer (`side-calls.md` §1),
stripped and unquoted.

## 3. Reflections (a new request in the same turn)

At most 3 per run (`max_reflections`); each is the full text of a new user message:

| Trigger | Text |
|---|---|
| the reply names repo files not in the chat (whole path, or a unique basename with `/ . _ -`) | `I added these files to the chat: <a, b>\nLet me know if there are others we should add.` (sorted names; the reply's edits are **not** applied) |
| malformed listing (`ValueError`) | the exception's message, e.g. `No filename provided before ``` in file listing` |
| any other exception while applying | `str(err)`, e.g. `'/app/regex.txt' is not in the subpath of '<repo>'` for an absolute path outside the repo (captured as `abspath-error`) |
| lint errors in written files ("Attempt to fix lint errors?" → yes) | the lint report (§4) |
| `--auto-test` (off under Harbor) | the test output |

## 4. The lint report

`Linter.lint` for each written file whose language tree-sitter knows (`filename_to_lang`):

```text
# Fix any errors below, if possible.

<lint text>
<tree_context of the file, error lines marked with █>
```

Python: `basic_lint` (tree-sitter parse errors), `compile()` (a traceback with the **absolute path** of the file),
and `flake8` run as `<sys.executable> -m flake8 --select=E9,F821,F823,F831,F406,F407,F701,F702,F704,F706
--show-source --isolated <relpath>`, reported as `## Running: <that command>\n\n<flake8 output>`; parts joined by
`"\n"`. The `tree_context` shows `<relpath>:` and numbered lines (`  3█print(…`, `  1│import sys`, `⋮` gaps). Other
languages: tree-sitter errors only. Multiple files are joined with blank lines; the files come from a Python `set`
(order depends on the hash seed). Host values: the absolute repo path and the interpreter path (Harbor's uv tool
venv, e.g. `/home/<agent>/.local/share/uv/tools/aider-chat/bin/python`).

## 5. URLs in the user's message

Before the first request, each `https?://…` in the task (regex `(https?://[^\s/$.?#].[^\s"]*[^\s,.])`, deduplicated
through a `set`) is offered ("Add URL to the chat?" → yes): `"\n\n" + "Here is the content of <url>:\n\n" +
<markdown>` is appended to the user's text. The scraper first offers to install Playwright (yes: `pip install
aider-chat[playwright]` and `python -m playwright install --with-deps chromium`), then uses Playwright or httpx and
converts HTML with pandoc/markdownify. On failure the content is empty (the header stays, followed by a blank line).
Several URLs come in set order.

## 6. Shell commands, never run

`whole` has no shell-command blocks. In other formats Aider collects ```` ```bash ```` blocks and asks "Run shell
command?" with `explicit_yes_required=True`, which `--yes` answers **no**; the model is not told.

## 7. Errors from the endpoint

Not shown to the model: they are printed, retried (`request-assembly.md` §6) or end the turn.
