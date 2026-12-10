# fx 0.0.16: side calls

**In a Harbor run fx makes no request except its main loop's** (offline: the first and only request was the main
request; no probe, no model list; board: 95.3% of calls on the main thread, the rest subagents and compaction).

| Request | When | Basis |
|---|---|---|
| none before the first request | — | 0.0.16 binary offline; board meter's first row is the main request |
| title | none: the title is the first words of the task (`set title`: "Write a regex expression that matches dates in"), no model call | board session log |
| subagents (`subagent` tool) | when the model spawns children: board 2.9% of trials, then many short blocking ones (median 9 per trial, 3 calls each) | board traces; source `core/subagent/` |
| compaction | `compaction.md` | source; board |
| auto-permission reviewer | only in `--auto` mode (`reviewer_model`); Harbor uses `--yolo` | source `openai_codex_permission_reviewer.zig`, `responses_permission_reviewer.zig` |
| nothing after the last reply | — | board (0.1% trailing) |

**Model names the board refused:** `openai/gpt-5.6-terra` (25 calls) and five others in 28 trials. These are subagent
`model` arguments the model typed, copying the example in the `subagent` tool's schema ("as a catalog model ID such as
openai/gpt-5.6-terra"); a child on a configured provider then requests that model id at our endpoint. Through KIT
such a request fails; the recording keeps it.

**Other hosts:** none in the offline runs (jail logs empty). `FX_AUTO_UPGRADE=0` turns off the update check; the
gateway model catalog is not fetched for a configured provider; `web_fetch` contacts URLs itself (not the model
endpoint).
