# Prompt assembly (9ef5fd0)

- **System message:** `drtulu2/prompts/prompt.json`'s `chat_template` system text, unchanged
  (`system-prompt-9ef5fd0.txt`, 1,477 characters). It names the two tools, the `browse <url> | rg …` habit, the
  10,000-character terminal limit and "a limited budget of 150 total `search` and `webterminal` calls". The 150 is
  the config's `max_tool_calls`; our run uses 20 (`wrapper.md`), and the prompt still says 150 because DR Tulu writes
  the number into the file, not from the config.
- **User message:** the question as it is (the BrowseComp-Plus template of `prompt.json` has one input variable,
  `question`, and no framing).
- **Tools:** `search(query)` (the `query_only` interface: one string, 10 results) and `webterminal(command)`, with
  the descriptions from `environment.py`/`webterminal_config.py` and Verifiers' schema form: `title` on the
  properties, `additionalProperties: false`, `strict: true` (`tools-9ef5fd0.json`).
- Nothing else is ever added: no date, no environment block, no reminders. The only later texts are the budget
  notices inside tool messages (`tool-results.md`).

The prompts are tuned for DR Tulu 2's own 4B model, which was trained on this exact loop (the
`browse <url> | rg -n -i` pipelines, many short calls). GLM-5.3-flash follows them well enough: it issues
`search` and `browse … | rg` pipelines from the first step, usually two calls per reply (`run README: How GLM fits`).
