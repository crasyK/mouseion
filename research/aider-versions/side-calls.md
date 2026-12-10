# Aider 0.86.2: every other request

Sources: `aider/repo.py` (`commit`, `get_commit_message`), `aider/history.py`, `aider/coders/base_coder.py`
(`summarize_*`, `move_back_cur_messages`, `check_for_urls`), `aider/models.py` (`ModelInfoManager`,
`simple_send_with_retries`), `aider/versioncheck.py`, `aider/analytics.py`, `aider/main.py`, `aider/scrape.py`,
LiteLLM 1.81.10 (`litellm_core_utils/get_model_cost_map.py`). Observed in the offline drivers (`README.md`):
`blocked.jsonl` of each scenario lists the refused requests.

## 1. Commit messages (to the model endpoint)

After every applied edit (`auto_commit`), and for a dirty file before it is edited (`dirty_commit`), `GitRepo.commit`
asks the **weak model** (= the main model here; `commit_message_models()` is `[weak, main]`, so on failure the same
model is asked again) through `simple_send_with_retries`, **not streamed**, same parameters as the main request
(`temperature: 0`, `extra_body` effort if forced):

```json
{"messages":[{"role":"system","content":"<commit_system>"},{"role":"user","content":"<context>\n# Diffs:\n<diff>"}],"model":"kit.glm-5.3-flash","temperature":0}
```

- `commit_system` (`prompts.py`): "You are an expert software engineer that generates concise, one-line Git commit
  messages based on the provided diffs.\n…\nEnsure the commit message:{language_instruction}\n- Starts with the
  appropriate prefix.\n…" with `{language_instruction}` = `\n- Is written in <Language>.` when a language is detected
  (`--commit-language`, else the chat language), else empty (container).
- user: `context` = for an edit commit, the current turn as text: for each `cur` message `"\n" + ROLE + ": " +
  content + "\n"` (ROLE upper-case, the reminder not included); for the linter's commit `Ran the linter`; for a dirty
  commit nothing. Then `"\n"` if there was context, then `# Diffs:\n` + `git diff` of the files (new files as
  `--- /dev/null`; per-file order follows a set).
- Skipped when the prompt exceeds the model's known context (unknown here: never skipped). Answer: content, reasoning
  removed, stripped, surrounding quotes removed. No answer → "Failed to generate commit message!" and the commit
  message becomes `(no commit message provided)`, which the commit note then quotes to the model.
- Timing: synchronous, between the reply and the next main request, in the main thread.

## 2. Chat-history summaries (to the model endpoint)

`compaction.md`: a background thread started after each commit when the history exceeds 1,024 tokens; system
`prompts.summarize`, user the history flattened as `# USER\n…\n# ASSISTANT\n…`, not streamed, `temperature: 0`.
**The process waits for the thread at exit**, so a summary request can be the last request of a trial, after the last
main reply. Its result is usually discarded.

## 3. Requests to other hosts

| Request | When | From |
|---|---|---|
| `GET https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json` (httpx, 5 s) | at `import litellm` (LiteLLM's cost map) unless `LITELLM_LOCAL_MODEL_COST_MAP=True`; falls back to the bundled copy | LiteLLM |
| the same URL (requests, 5 s) | first `Model(...)`: Aider's own `ModelInfoManager` cache `~/.aider/caches/model_prices_and_context_window.json`, refreshed when older than 24 h; on failure an empty `{}` is cached | Aider |
| `GET https://pypi.org/pypi/aider-chat/json` | `--check-update` (default on), once per 24 h per `HOME` (`~/.aider/caches/versioncheck`): every fresh container | Aider |
| PostHog `https://us.i.posthog.com` events (`launched`, `repo`, `auto_commits`, `message_send_starting`, `message_send`, `exit`, …) | only if analytics were opted in: in a fresh `HOME`, a random UUID is created and Aider asks when its first six hex digits are ≤ `199999` (10%); `--yes` answers **yes** and saves it | Aider (`posthog` client, background thread) |
| the task's URLs | `--detect-urls` (default on), before the first request, after the Playwright install offer (§4) | Aider scraper |
| `pip`/`playwright` downloads (PyPI, Playwright CDN, apt mirrors) | the Playwright install a URL triggers | subprocesses |

None of these reach the model endpoint, and none change the main requests' bytes, except the scraped pages.

## 4. Things `--yes` says yes to

`io.confirm_ask` returns "y" for every question unless the question needs an explicit yes (shell commands), so a
Harbor run also:

- adds `.aider*` to the repo's `.gitignore` (creating it) — "Add .aider* to .gitignore (recommended)?";
- opens URLs with `webbrowser.open`: "Open documentation url for more info?" after the unknown-model warning
  (`https://aider.chat/docs/llms/warnings.html`) and "Would you like to see what's new in this version?" on the first
  run of a version in a `HOME` (`https://aider.chat/HISTORY.html#release-notes`). In a container without a browser
  this does nothing; with a console browser on `PATH` (`www-browser`, `links`, `lynx`, `w3m`) Python's `webbrowser`
  would run it and wait;
- installs Playwright and Chromium when the task has a URL;
- opts in to analytics when asked (§3).

## 5. Retries

Side requests retry like main requests (`request-assembly.md` §6), identical bodies.
