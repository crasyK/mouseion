# MiniMax Code 0.7.10: prompt assembly

Source: the npm package's templates (`assets/agents/_v2/tui/SYSTEM.md.hbs`, `assets/agents/_v2/*.hbs`,
`assets/agents/mavis/*`, `assets/agents/builtin-agents.json`), the bundled runtime (`chunks/*.js`, minified), the public
repository at `3c21163` (a 0.7.2-era snapshot, readable TypeScript: `packages/local-runtime-v2`, `packages/agent-core`)
for structure; checked against the captures.

## Shape of the first request (`mcode exec`, Harbor's config)

```text
developer  system prompt: tui/SYSTEM.md.hbs rendered (19,273 chars) + <available_skills>
user       <system-reminder> <deferred-tool-catalog> … (13 on-demand tools)          string content
user       [ {type:"text", text: "<system-reminder> <agent-context> … </system-reminder>\n\n<task>"} ]
```

The task is appended to the agent-context reminder **inside the same text part** (`\n\n` between). The first two user
messages are not merged with each other. The system prompt goes as role **`developer`** (pi-ai's rule: a reasoning
model and `supportsDeveloperRole`, which pi-ai's compat detection leaves true for an unknown base URL).

## System prompt (`system-prompt-0.7.10.txt`)

The template for `--prompt-mode tui` (the default; `coding` and `work` select other templates, Harbor passes none):

1. Identity (persona on): "You are a coding agent running in the MiniMax Code terminal, developed by MiniMax. …".
2. `# Harness` (11 bullets: reminders, output locations, workspace-first search, verify files, markdown output,
   permission mode, prefer dedicated tools, parallel calls, `file_path:line_number`, sequential dependent calls,
   conventions, no secrets). A PTC (`run_code`) variant exists, off (`beta.ptc` not set for this build/route).
3. `# Web Research` (when and how to use `web_search`/`web_fetch`).
4. `# Core Judgment`, `# Communication & Delivery` (`## Response Style`, `## Preamble messages`, `## Final response`,
   `## References`, `## Deliverable Files`).
5. `# Environment`: `Session environment details:` + `Primary working directory: ${CWD}`, `Is a git repository:
   true|false`, `Platform: linux`, `Shell: ${SHELL_VERSION}` (`bash 5.2.21 (/bin/bash)`: version string from the
   shell), `OS Version: ${OS_RELEASE} (${OS_VERSION})` (`Ubuntu 24.04.5 LTS (linux 6.8.0-151-generic x64)`: from
   `/etc/os-release` and uname), `Model: kit.glm-5.3-flash`, `appLocale: en-US`, `region: cn`,
   `activeDataDir: ${DATA_DIR}` (`/tmp/harbor-mcode` under Harbor), then four fixed paragraphs about the working
   directory, shell/OS-specific commands, runtime-owned files and not touching `activeDataDir`.
6. Memory section: only with `memory.enabled` (false in Harbor's config; absent).
7. `<available_skills>` … `</available_skills>`: 15 built-in skills, one line each (`minimax-code-product`,
   `control-in-app-browser`, `deep-research`, `deploy-website`, `edit-deployed-website`, `init`, `lark-tools`,
   `llm-call`, `resume-codex`, `skill-creator`, `skill-refiner`, `space`, `visual-page`, …); some lines are cut at a
   fixed length (e.g. `lark-tools` ends mid-word `UR`).

`region: cn` is the default region (no login; `MAVIS_REGION`/`MCODE_REGION` change it); it also picks
`agent.minimax.cn` for the remote calls (`side-calls.md`).

## The two user messages

- **Deferred tool catalog** (`first-messages-0.7.10.txt`, message 1): the 13 built-in on-demand tools (`browser`,
  twelve `space_*`), each `"name": "description…"` with descriptions cut at a fixed length and `…`; how to load them
  (`tool_search`, `mcp_invoke`).
- **Agent context + task** (message 2): `<agent-context>` with `assistant: MiniMax Code  # public identity`,
  `agentName: mavis  # routing ID`, `sessionRole: root`, `sessionId: ${SESSION_ID}` (`mvs_<32 hex>`),
  `date: ${DATE_TIME}` (`Thu Nov 26 2026 17:37 GMT+0000 (Coordinated Universal Time)`: JS `Date.toString()` cut to
  minutes), then `<media-output-reminder>` and `<mcode-tools-master-reminder>`, `</system-reminder>`, `\n\n`, the task.
  **0.7.9 differs only here:** `SESSION ROLE: root` and `YOUR SESSION ID: …` instead of `sessionRole`/`sessionId`
  (all request bytes otherwise identical, run `m6v079`).

## Host values

| Value | Where | Form |
|---|---|---|
| `${CWD}` | system prompt (environment) | absolute path |
| git flag | system prompt | `true`/`false` |
| `${SHELL_VERSION}` | system prompt | `bash <version> (<path>)` |
| `${OS_RELEASE}`, `${OS_VERSION}` | system prompt | `PRETTY_NAME` of `/etc/os-release`; `linux <uname -r> <arch>` |
| model id | system prompt | the custom model id |
| `appLocale`, `region` | system prompt | `en-US`, `cn` (defaults) |
| `${DATA_DIR}` | system prompt; compaction summary paths | `MINIMAX_DATA_DIR` |
| `${SESSION_ID}` | agent context; post-compaction reminder; header | `mvs_<32 hex>` |
| `${DATE_TIME}` | agent context | `Www Mmm DD YYYY HH:MM GMT+hhmm (<zone name>)` |

## Sub-agent (`explore`)

`subagent-explore-system-prompt-0.7.10.txt` (12,313 chars): "Evidence-first and precise. …", `# Role: Explore`, then
shared parts; its first user message (`subagent-explore-first-user-0.7.10.txt`) carries its own agent context
(`agent: Explore`, `agentName: explore`, `sessionRole: branch`, `sessionId`, `parentSessionId`, `resultDelivery: …`,
`date`) and the delegated prompt after `\n\n`; it gets no deferred-tool catalog; 9 tools (`read`, `bash`, `grep`, `glob`, `skill`,
`web_fetch`, `web_search`, `tool_search`, `mcp_invoke`). Same model, effort and limits as the parent.

## Model-specific parts

None for GLM. MiniMax-M3 has its own compaction trigger (90% of 512K/1M) and catalog limits; a custom provider model
gets defaults: window 200,000, output 16,384, `reasoning: true` and a switchable thinking toggle written by
`provider add`, effort only if the model entry lists `thinking.effortOptions`.
