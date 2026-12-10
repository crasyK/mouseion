# Tool results (9ef5fd0)

Calls run in order, one tool message per call (`environment.py` `_env_response`, Verifiers' `StatefulToolEnv`).
The copy's port is `harnesses/dr-tulu2/9ef5fd0/tools.py` and the three host handlers of `run.py`.

**search(query)** → `POST <search-url>/search` `{"mode":"query","query","num_results":10,"parameters":{},"model_path":"localsearch:browsecomp-plus"}`
(literegistry-tool-client's `SearchClient`). The tool message is `_format_search_output`: per result
`**<title>**\n<snippet>\nSource: <url>`, results joined by a blank line; no results → the service's JSON as it is.
An empty query raises `query is required`; extra or missing arguments raise Python's `TypeError` texts.

**webterminal(command)** (literegistry's `WebTerminalExecutionClient` with a `WebAssetStore`):
- `browse <url> [| pipeline]`: the URL gets an asset id `asset_<uuid4 hex>` (once per URL per rollout), the page is
  fetched through the search service's URL mode (`{"mode":"url","url","model_path"}`) and cached, then
  `POST /terminal {"contents": <page>, "command": <pipeline or "cat">, "truncation": 10000}`.
- `cat asset_<id> … [| pipeline]`: the cached pages joined by a blank line, then the same terminal call.
- anything else: `POST /terminal` with empty contents (the service's whitelist decides).
- The tool message is the terminal answer as `json.dumps({...}, ensure_ascii=False, sort_keys=True)` with the keys
  `execution_time, exit_code, stderr, stdout, success, truncated, truncated_characters`.
- A fetch that fails (the corpus lacks the URL: HTTP 404) is tried 3 times (the client's `max_retries`), then the
  message is a failed terminal payload whose stderr reads
  `cat: asset_<hex>: failed to fetch <url>: Gateway URL fetch request (localsearch:browsecomp-plus) failed with HTTP 404 at http://svc:8000/search: {"detail":…}`.
  The asset id, a uuid4, shows only here; the world log keeps the draws.

**Errors** (the environment's error formatter, `f"{e}"`): a tool that raises gives its exception's text; an unknown
tool gives `'<name>'` (a `KeyError`) and counts toward the budget; arguments that aren't JSON give Python's
`json` error text (`Expecting value: line 1 column 1 (char 0)`) and don't count; arguments that aren't an object give
`Tool arguments must be a JSON object`.

**Budget notices** (`_budget_warning`, appended to a counted call's tool message after a blank line):
- once, when the output tokens left ≤ floor(262,144 × 0.1): `… {remaining:,} of {limit:,} …` (the token warning);
- once, when the turns left ≤ max(1, floor(max_turns × 0.1)): the turn warning;
- on the budget's last call (call 20 here): `IMPORTANT: This was your last allowed tool call. Do not call another
  tool. Answer the question now using the evidence you have gathered.`;
- a call beyond the budget doesn't run: `Tool not executed: tool-call budget exhausted. <final warning>`.

**Stop conditions** (checked after each reply, before its calls run): an error; a reply with calls once 20 calls
are counted (`stop_after_tool_budget`: the 21st call's reply ends the rollout without running it); a reply without
calls; max_turns (21) replies; 262,144 output tokens; an overlong prompt.
