# little-coder: versions and what 1.20.0 sends

little-coder (github.com/itayinbarr/little-coder, npm `little-coder`, Apache-2.0) is a coding agent for small local
models. It is pi (`@earendil-works/pi-coding-agent` 0.83.0) plus 31 extensions in `.pi/extensions/` and a system
prompt (`AGENTS.md`). Specialized round 2, batch 1 (decision 35), survey pin **1.20.0** (2026-09-18). Source: the npm
tarball `little-coder-1.20.0.tgz` (sha-checked in the run's `Dockerfile`), repository commit `52d56f4`
(`itayinbarr-little-coder-52d56f4`), with the Harbor adapter `benchmarks/harbor_adapter/little_coder_agent.py` and
`benchmarks/rpc_client.py`.

Files here:

| File | What |
|---|---|
| `prompt-assembly.md` | how the system prompt and the first user turn are built (AGENTS.md, cwd line, adapter prompt, knowledge-inject, skill-inject) |
| `system-prompt-1.20.0.txt` | the system (`developer`) message as sent, cwd `/work` |
| `tools-1.20.0.json` | the three tools as sent in TB mode |
| `request-assembly.md` | the request body: keys, `max_completion_tokens` clamp, message forms, reasoning replay |
| `example-requests-1.20.0.json` | the first and third request of `regex-log__9AVn723` (prompt and tools by reference) |
| `tool-results.md` | the shell proxy, the result text, argument checks, the write guard, the cut-off calls |
| `side-calls.md` | the startup probes (`GET /props`, `GET /v1/models`) |
| `compaction-memory.md` | context-watchdog, pi's post-run compaction, thinking-budget, no memory |
| `harbor.md` | the adapter, the run's end, Mouseion's wrapper and its changes |
| `pi-0.83-vs-1.5.2.md` | where pi 0.83 differs from Mouseion's pi 1.5.2 rebuild |

## The loop in one paragraph

The Harbor adapter starts `pi --mode rpc` with all 31 extensions, the tools `ShellSession,ShellSessionCwd,
ShellSessionReset`, `--no-context-files` and `--system-prompt AGENTS.md`, sends one prompt (the adapter's TB framing
around the task) and answers ShellSession's tool requests by running each command in the task container. pi's agent
loop (pi-agent-core 0.83) sends a request, runs the reply's calls (validated, guarded, then executed in call order),
and asks again until a reply has no calls; between turns extensions steer (quality-monitor: an empty reply or the
same calls as the last turn) or queue follow-ups (output-parser: tool calls written as text; finalize-warn at turn 36;
thinking-budget after an aborted reply), one message at a time. The turn cap aborts the 41st turn (40 requests).
The adapter ends the trial at the first `agent_end`: it closes pi's stdin, waits 3 s and kills pi.

## Extensions (31) in a Terminal-Bench run

Active and modelled by the copy: **benchmark-profiles** (temperature 0.3 for `terminal_bench`), **knowledge-inject**
(algorithm entries scored against the prompt, budget 200), **skill-inject** (only its research directive can fire on
the first prompt with these tools), **quality-monitor** (empty / repeated calls → steer; backs off after 2),
**output-parser** (text tool calls → follow-up), **finalize-warn** (follow-up queued at turn 36),
**thinking-budget** (reply aborted when its reasoning passes 4096 estimated tokens; follow-up), **turn-cap** (40),
**write-guard** (shell writes to existing files refused), **shell-session** (TB mode: the adapter's proxy),
**tool-gating** (only the three tools; none else is offered), **llama-cpp-provider** (the startup probes; context
window from `models.json`).

Active, not reached in the recordings and not modelled: **context-watchdog** (mid-run compaction at 80% of the
window: 26214 tokens; the largest prompt recorded was 13039; the replay says so if it would fire), pi's own
post-run compaction (threshold 16384 after `agent_end`, inside the adapter's 3 s; a follow-up the same).

No effect with these tools or in RPC mode: bg-shell, branding, browser, browser-extract-retention, checkpoint (writes
backups of edited files; no edit tool), clear-command, deep-research, evidence, evidence-compact, extensions-info,
extra-tools, hello, permission-gate (accept-all, see `harbor.md`), phase-model, plan-mode, project-context
(`--no-context-files`; also nothing found from `/work`), prompt-history, read-guard, read-guard-edit, shortcuts-help,
subagent, update-notice.
