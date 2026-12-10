# mini-swe-agent 2.4.6: requests other than the main loop's

**To the model endpoint: none.** No title, summary, probe, model-list or model-info request; every request is the
main loop's `POST /chat/completions` (identical re-sends after a failure included, `request-assembly.md` §6). The
board saw the same: 0 side calls per trial (`board-trajectories/pass1`: "no side calls"), and the 8 requests of its
trial `regex-log__TtFeroy` are all chat completions.

**Elsewhere, from the process:**

| When | What | Where to |
|---|---|---|
| `import litellm` (start) | the model cost map: one GET of `https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json` (timeout 5 s; on a retryable failure a background thread retries, up to 3 attempts), done by LiteLLM's Rust extension; falls back to the bundled copy. Off with `LITELLM_LOCAL_MODEL_COST_MAP=True` | GitHub, not the proxy: not recorded |
| after each answer | `litellm.cost_calculator.completion_cost(response, model="openai/kit.glm-5.3-flash")`: a lookup in that map; the model isn't in it, the error is swallowed (`MSWEA_COST_TRACKING=ignore_errors`) and the cost is 0 | local |
| start | `dotenv.load_dotenv(~/.config/mini-swe-agent/.env)`, `platform.uname()` (which runs `uname -p` for `processor`) | local |

Observed offline: under `strace -f -e trace=connect`, a whole run (import, 9 requests, exit) attempts no connection
except the cost map's DNS lookups (blocked by the injection); the endpoint's requests went to the stand-in transport.

**Timing:** nothing happens after the last reply that touches the network (the trajectory is written locally after
every step, Harbor converts it on the host). A Harbor wrapper needs no wait after mini exits.

**Not checked:** LiteLLM's other remote documents named in `litellm/__init__.py` (`blog_posts_url`,
`anthropic_beta_headers_url`, `autorouter_presets_url`) are not fetched in this path as far as strace shows.
