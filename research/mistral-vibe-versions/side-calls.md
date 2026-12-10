# Mistral Vibe 3.1.5: side calls

**To the model endpoint, in programmatic mode: none besides the agent's chat completions and compaction.** Across all
captured runs every request was `POST /chat/completions` to `api_base`: no `/models` lookup, no probe, no token-count
call, no title, no turn summary, nothing after the final answer.

| Possible call | Why it doesn't happen under Harbor |
|---|---|
| Session title | `_auto_titles_enabled`: only the `cli`, `desktop`, `acp` entrypoints; `vibe -p` is `programmatic` |
| Turn summary / narration (`turn_summary.md`) | TUI and voice features |
| Image description (`vision_describe.md`) | only for images sent to a model without image input |
| Smart-approve classifier | only with the `smart-approve` policy; Harbor passes `--auto-approve` |
| Worktree name (`worktree_name.md`) | only with `--worktree` |
| Model availability / catalogue (`vibe/core/llm/model_probe.py`, `model_availability_port.py`) | Mistral backend and model pickers; the generic provider's window is not looked up (the session assumes 262,144 with a `window_guessed` warning) |
| Compaction summary | **does happen** at the threshold (`compaction.md`); a request on the agent's route |

**Elsewhere:**

| What | Status under Harbor |
|---|---|
| GrowthBook experiments (Mistral) | off: needs `enable_telemetry` |
| Sentry crash reports (vibe-rs has a DSN compiled in; the app server gets it as `VIBE_CRASH_REPORT_DSN`) | off: headless vibe-rs initialises Sentry disabled; the app server needs `enable_telemetry` |
| Update checks, auto-update | off (`enable_update_checks`, `enable_auto_update` false) |
| System keyring (Secret Service over D-Bus) | read for stored keys at start ("Reading API keys from the system keyring…"); no keyring in a container; the key comes from the environment |
| The skills registry cache cleanup, plugin unpacking | local files under `$VIBE_HOME` |

The offline runs confirm it: under strace's connect block the only attempt by any of the three processes was glibc's
`/var/run/nscd/socket`.
