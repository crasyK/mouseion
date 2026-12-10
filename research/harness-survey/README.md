# Harness survey: what Mouseion can simply analyse

Survey of 2026-11-25 for `docs/plan-automation.md` §5. It sorts every harness on the list into **analysable**,
**analysable, black box**, or **Round X**. Research only: nothing was installed, run or signed up for. The table is
also in [`harnesses.csv`](harnesses.csv), with the same columns.

## Method

- **The list:** the 12 Harness Leaderboard harnesses, the 27 in plan rounds 4–7, and 9 additions (marked
  `addition`): the coding agents with a Harbor 0.27.0 adapter that weren't on the list, plus Continue CLI and Letta
  Code. Agent frameworks with Harbor adapters (LangGraph, Strands, DeerFlow, NeMo Agent, Eve, Fabric) are not
  coding-agent CLIs and are left out.
- **Criteria** (the brief's): (1) the harness can be pointed at our endpoint by its own documented setting, with no
  launcher and no interception; (2) it runs headless, or Harbor ships an adapter; (3) its source is readable (a flag,
  not an exclusion); (4) its runner language. Failing 1 or 2 means **Round X**. Failing 3 means **black box**.
- **Sources:** the vendors' docs and repos, read with `gh api`, `npm view` (metadata only) and plain HTTP fetches;
  Harbor 0.27.0's installed agents (`harbor/agents/installed/`, read-only) for which adapters exist and how each one
  sets the endpoint. A Harbor-only claim is marked "(Harbor …py)". Anything not confirmed is marked "unconfirmed".
- **Versions** are the latest stable release on 2026-11-25 (GitHub release, npm or PyPI), unless noted.

**API shapes and our proxy.** The recorder forwards whatever path it gets to KIT, which serves Chat Completions
(`proxy/README.md`). Most harnesses can speak Chat Completions to a custom endpoint. Five can't: **Codex** and
**Muse Code** (Responses only), **Claude Code** (Anthropic Messages only), **Gemini CLI** and **Antigravity**
(Gemini generateContent only). Whether KIT serves those shapes wasn't checked, so these five may need a translation
layer in the proxy. That is our proxy's work, not a failure of criterion 1.

## Table

| harness | list | maintainer | current version (2026-11-25) | licence | source | language | custom endpoint (how; API shapes; source) | headless mode | Harbor 0.27.0 adapter | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| Claude Code | board 2.1.300 | Anthropic | 2.1.332 | proprietary (npm: 'SEE LICENSE IN README.md'; © Anthropic, all rights reserved) | closed; github.com/anthropics/claude-code holds no source. npm ships a native binary since 2.1.126 (2026-04-30); 2.1.125 was the last plain-JS `cli.js` (npm registry) | TS (compiled to a native binary) | yes: `ANTHROPIC_BASE_URL`; Anthropic Messages only (https://code.claude.com/docs/en/llm-gateway) | `claude -p` (https://code.claude.com/docs/en/headless) | yes (claude-code) | analysable, black box — board 2.1.300 is binary-only; readable JS only up to 2.1.125. Messages shape only |
| Codex | board 0.162.1 | OpenAI | 0.172.0 (npm @openai/codex) | Apache-2.0 | https://github.com/openai/codex | Rust | yes: `openai_base_url` or `[model_providers.<id>] base_url` in config.toml; OpenAI Responses (`wire_api = "responses"`) (https://developers.openai.com/codex/config-advanced) | `codex exec` (https://developers.openai.com/codex/noninteractive) | yes (codex) | analysable — Responses shape only |
| DeepSeek Harness (dsh) | board 0.2.2-rc.1 | DeepSeek | 0.2.2-rc.5 (npm @deepseek-ai/dsh); 0.2.3-alpha.2 newest tag | MIT | https://github.com/deepseek-ai/deepseek-harness | TS (built on pi's `@earendil-works/pi-ai`) | yes: provider route `baseURL` + `api` (openai-completions, openai-responses, anthropic-messages, …) (https://github.com/deepseek-ai/deepseek-harness/blob/main/docs/config-catalog.md) | `dsh headless "task"` / `dsh --profile headless --json` (https://github.com/deepseek-ai/deepseek-harness/blob/main/docs/cli-help.md) | no | analysable — needs our own Harbor wrapper; only prereleases exist |
| fx | board 0.0.16 | Vercel Labs | 0.0.17 | Apache-2.0 | https://github.com/vercel-labs/fx | Zig | yes: named connection with `protocol` + `base_url`; Chat Completions, Responses, Anthropic Messages (https://fx.sh/docs/configure-fx/custom-model-connections) | `fx ask --json` (README; Harbor fx.py) | yes (fx, fx-dev) | analysable — Zig: no Fausth engine in its language |
| Grok Build | board 1.0.77 | xAI (SpaceXAI) | 1.0.77 per docs.x.ai (stable channel); unconfirmed whether newer | Apache-2.0 (published source) | https://github.com/xai-org/grok-build — snapshot at 1.0.45, last synced 2026-09-29 | Rust | yes: `[model.<id>]` with `base_url`, `api_backend = chat_completions \| responses \| messages`; `GROK_MODELS_BASE_URL` (https://docs.x.ai/build/settings/reference) | `grok -p` (https://docs.x.ai/build/cli/headless-scripting) | yes (grok-build) | analysable — public source lags the binary (1.0.45 vs 1.0.77): recent changes black box |
| Hermes Agent | board v0.22.1 (we: 0.22.6) | Nous Research | 0.23.4 | MIT | https://github.com/NousResearch/hermes-agent | Python | yes: OpenAI-compatible base URL in config (https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/configuring-models.md); used in our recordings | one-shot via Harbor adapter (hermes.py) | yes (hermes) | analysable — in progress (round 1) |
| Kimi Code | board 2.2.0 | Moonshot AI | 2.8.0 (npm @moonshot-ai/kimi-code) | MIT | https://github.com/MoonshotAI/kimi-code | TS (not Python: the Python `kimi-cli` is archived) | yes: providers by protocol: OpenAI-compatible, Anthropic (https://www.kimi.com/code/docs/en/kimi-code-cli/configuration/providers); Harbor: `KIMI_MODEL_BASE_URL` | `kimi --prompt` (Harbor kimi_code.py) | yes (kimi-code) | analysable |
| mini-swe-agent | board 2.4.6 | SWE-agent team (Princeton/Stanford) | 2.4.6 (2026-07-23) | MIT | https://github.com/SWE-agent/mini-swe-agent | Python | yes: LiteLLM `api_base` / `custom_llm_provider` in the YAML config; Chat Completions (and others via LiteLLM) (https://mini-swe-agent.com/latest/models/local_models/) | `mini-swe-agent --yolo --task=…` (Harbor mini_swe_agent.py) | yes (mini-swe-agent) | analysable |
| OpenClaw | board 2026.11.1 | OpenClaw | 2026.11.10 | MIT | https://github.com/openclaw/openclaw | TS | yes: `models.providers.<id>.baseUrl` with `api` openai-completions / openai-responses / anthropic-messages (https://docs.openclaw.ai/gateway/config-tools/custom-providers) | `openclaw agent --local --json` / `openclaw agent exec` (https://docs.openclaw.ai/cli/agent) | yes (openclaw) | analysable |
| OpenCode | board 2.2.6 (we plan 2.2.7) | Anomaly (ex-SST) | 2.4.1 (npm @opencode/cli; 1.x is `opencode-ai`) | MIT | https://github.com/anomalyco/opencode | TS (npm 2.x ships native binaries) | yes: custom provider, `package: @opencode/ai/providers/openai-compatible`, `settings.baseURL`; Chat Completions, Anthropic (https://opencode.ai/docs/providers) | `opencode run` (https://opencode.ai/docs/cli) | yes (opencode, opencode-v2) | analysable |
| pi | board 1.2.0 (we: 1.5.2) | Earendil (Mario Zechner) | 1.6.1 | MIT | https://github.com/earendil-works/pi | TS | yes: `models.json` custom providers; Chat Completions, Responses, Anthropic Messages, … (https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/custom-provider.md) | `pi -p` | yes (pi) | analysable — done |
| Qwen Code | board 0.25.2 | Alibaba Qwen | 0.28.4 | Apache-2.0 | https://github.com/QwenLM/qwen-code | TS | yes: `OPENAI_BASE_URL` / settings; Chat Completions (https://qwenlm.github.io/qwen-code-docs/en/users/configuration/auth/) | `qwen -p` (https://qwenlm.github.io/qwen-code-docs/en/users/features/headless/) | yes (qwen-code) | analysable |
| Gemini CLI | plan R4 | Google | 0.71.1 | Apache-2.0 | https://github.com/google-gemini/gemini-cli | TS | yes: `GOOGLE_GEMINI_BASE_URL`; Gemini generateContent only (https://github.com/google-gemini/gemini-cli/blob/main/docs/reference/configuration.md) | `gemini -p` (https://geminicli.com/docs/cli/headless/) | yes (gemini-cli) | analysable — Gemini shape only |
| Cline (CLI) | plan R4 | Cline Bot Inc. | CLI 3.0.75 (npm `cline`); extension v4.1.27 | Apache-2.0 | https://github.com/cline/cline | TS | yes: `cline auth -p <provider> -k <key> -m <model> -b <baseurl>`; OpenAI-compatible provider (https://docs.cline.bot/cline-cli/cli-reference) | `cline --json "task"`, piped stdin (https://docs.cline.bot/cline-cli/overview) | yes (cline-cli; base_url not wired, BYOK via provider) | analysable |
| Aider | plan R4 | Aider-AI (Paul Gauthier) | 0.86.0 (GitHub, 2025-08-09); PyPI 0.86.2 | Apache-2.0 | https://github.com/Aider-AI/aider | Python | yes: `OPENAI_API_BASE` (LiteLLM); Chat Completions (https://aider.chat/docs/llms/openai-compat.html) | `aider --message` (https://aider.chat/docs/scripting.html) | yes (aider) | analysable — dormant: no release since 2025-08, last push 2026-05 |
| OpenHands | plan R4 | All Hands AI | 1.46.0 (GitHub); CLI repo OpenHands-CLI 1.16.0 | MIT (outside `enterprise/`) | https://github.com/OpenHands/OpenHands | Python (agent/SDK; repo mostly TS frontend) | yes: `LLM_BASE_URL` / Base URL setting (LiteLLM) (https://docs.openhands.dev/openhands/usage/llms/openai-llms) | `openhands --headless -t` (https://docs.openhands.dev/openhands/usage/cli/headless) | yes (openhands, openhands-sdk) | analysable |
| Kiro (CLI) | plan R5 | AWS | CLI 3.6.0 (2026-11-24, kiro.dev changelog) | proprietary | closed (github.com/kirodotdev/Kiro is issues only) | unconfirmed | no: models from Kiro's catalog only (https://kiro.dev/docs/models/); custom endpoint is an open request (https://github.com/kirodotdev/Kiro/issues/9367) | yes, `KIRO_API_KEY` + headless flags (https://kiro.dev/docs/cli/headless/) | no | Round X: no custom endpoint (talks only to AWS's Kiro service) |
| Junie (CLI) | plan R5 | JetBrains | unconfirmed (rolling installer) | proprietary | closed | unconfirmed (JVM likely) | yes: custom model profile JSON with `baseUrl` (full path) and `apiType` OpenAICompletion / OpenAIResponses / Google / Anthropic (https://junie.jetbrains.com/docs/custom-llm-models.html) | headless mode (https://junie.jetbrains.com/docs/junie-cli.html); Harbor runs `junie --task` | yes (junie; Harbor wires BYOK keys, not base URL) | analysable, black box |
| IBM Bob (Bob Shell) | plan R5 | IBM | unconfirmed | proprietary | closed | unconfirmed | no setting found: shell config covers general/MCP only (https://bob.ibm.com/docs/shell/configuration/configuring); FAQ "Can I choose which model Bob uses?" not readable (https://bob.ibm.com/docs/shell/faq); unconfirmed | non-interactive sessions exist (https://bob.ibm.com/docs/shell) | no | Round X: no documented custom endpoint (IBM's service only, unconfirmed) |
| GitHub Copilot CLI | plan R5 | GitHub | 1.0.115 (npm @github/copilot) | proprietary (GitHub Copilot CLI License) | closed; npm loader + native binaries; https://github.com/github/copilot-cli is docs/issues | unconfirmed (native binary) | yes (BYOK): `COPILOT_PROVIDER_BASE_URL`, type openai / azure / anthropic, `wireApi: responses` option; `COPILOT_OFFLINE=true` keeps it off GitHub (https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/use-byok-models) | `copilot -p … --output-format json` (Harbor copilot_cli.py) | yes (copilot-cli) | analysable, black box |
| Cursor CLI | plan R5 | Anysphere | unconfirmed (rolling) | proprietary | closed | unconfirmed | no: CLI docs and Harbor adapter offer only `CURSOR_API_KEY` to Cursor's backend (https://cursor.com/docs/cli/overview) | `agent -p` (https://cursor.com/docs/cli/headless) | yes (cursor-cli, no base_url) | Round X: no custom endpoint (Cursor's backend only) |
| Roo Code | plan R6 | Roo Code Inc. | 3.54.0 (final, 2026-05-15) | Apache-2.0 | https://github.com/RooCodeInc/Roo-Code (archived) | TS | yes in the extension (OpenAI-compatible provider) | no: VS Code extension only, no CLI found | no | Round X: discontinued (repo archived 2026-05-15) and no headless mode |
| Kilo Code (CLI) | plan R6 | Kilo-Org | 7.8.32 (npm @kilocode/cli) | MIT | https://github.com/Kilo-Org/kilocode | TS (OpenCode-based CLI) | yes: `provider.<id>.options.baseURL` in kilo.json, openai-compatible (https://kilo.ai/docs/providers/openai-compatible) | `kilo run [message..]`, `--auto` (https://kilo.ai/docs/cli) | no | analysable — needs our own Harbor wrapper; CLI is an OpenCode descendant, not a Cline fork |
| Goose | plan R6 | AAIF (Linux Foundation; ex-Block) | 1.61.0 | Apache-2.0 | https://github.com/aaif-goose/goose | Rust | yes: `OPENAI_HOST` / custom providers; Chat Completions, Anthropic (https://goose-docs.ai/docs/getting-started/providers) | `goose run -t` (https://goose-docs.ai/docs/guides/running-tasks) | yes (goose) | analysable |
| SWE-agent | plan R6 | SWE-agent team | 1.1.0 (2025-05-22; main still active) | MIT | https://github.com/SWE-agent/SWE-agent | Python | yes: LiteLLM `api_base` in the config (https://swe-agent.com/latest/installation/keys/) | `sweagent run` (Harbor swe_agent.py) | yes (swe-agent) | analysable |
| Mistral Vibe | plan R6 | Mistral AI | 3.1.5 | Apache-2.0 | https://github.com/mistralai/mistral-vibe | Python (a Rust CLI is being added: docs/adr/0016) | yes: config.toml provider with `api_base`, backend `generic`; Chat Completions (Harbor vibe.py; vendor page unconfirmed) | `vibe --prompt` (https://github.com/mistralai/mistral-vibe/blob/main/docs/README.md) | yes (vibe) | analysable |
| Trae Agent | plan R6 | ByteDance | no releases; main (last push 2026-02-05) | MIT | https://github.com/bytedance/trae-agent | Python | yes: `base_url` per provider / `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL` (https://github.com/bytedance/trae-agent#using-base-url) | `trae-cli run "task"` (README) | yes (trae-agent) | analysable — dormant since 2026-02 |
| Amp | plan R7 | Amp (ex-Sourcegraph) | rolling (npm 0.0.1795608053-gcec25c) | proprietary | closed (npm wraps a binary) | unconfirmed | no: Amp picks the models ("Multi-Model"), no BYOK setting in the manual (https://ampcode.com/manual) | Execute mode (manual) | no | Round X: no custom endpoint (Amp's service only) |
| Factory Droid | plan R7 | Factory | 1.20.0 (npm @factory/cli) | proprietary (UNLICENSED) | closed (native binaries) | unconfirmed | yes (BYOK): `customModels` with `baseUrl`, provider `anthropic` / `openai` (Responses) / `generic-chat-completion-api` (https://docs.factory.ai/cli/byok/overview) | `droid exec` (https://docs.factory.ai/cli/droid-exec/overview) | no | analysable, black box — needs our own Harbor wrapper |
| Augment Auggie | plan R7 | Augment Code | 1.2.3 (npm @augmentcode/auggie) | proprietary (custom licence) | closed, but npm ships a 16 MB JS bundle | TS/JS | no documented setting: SDK `apiUrl` points at Augment's own tenant API (https://docs.augmentcode.com/cli/overview); unconfirmed | `auggie --print` (https://docs.augmentcode.com/cli/overview) | no | Round X: no custom endpoint (Augment's service only) |
| Antigravity CLI (agy) | plan R7 | Google | unconfirmed | proprietary | closed | unconfirmed | yes: `GOOGLE_GEMINI_BASE_URL`; Gemini generateContent only (https://antigravity.google/docs/cli/install; Harbor antigravity_base_url.py) | `agy -p` (https://antigravity.google/docs/cli/headless.md) | yes (antigravity-cli, antigravity-sdk) | analysable, black box — Gemini shape only |
| Zed agent | plan R7 | Zed Industries | Zed 1.29.3 | GPL-3.0 (editor; mixed GPL/AGPL/Apache crates) | https://github.com/zed-industries/zed | Rust | yes in the editor: OpenAI- and Anthropic-compatible providers (https://zed.dev/docs/ai/llm-providers) | no: in-editor only; CLI agent prompts are an open PR (https://github.com/zed-industries/zed/pull/62060) | no | Round X: no headless mode |
| Crush | plan R7 | Charm | 0.102.0 | FSL-1.1-MIT (source-available, MIT after 2 years) | https://github.com/charmbracelet/crush | Go | yes: custom providers, type `completions` / `responses` / `messages` (https://github.com/charmbracelet/crush#custom-providers) | `crush run "prompt"` (internal/cmd/run.go) | no | analysable — Go: needs a Go runner; own Harbor wrapper |
| Muse Code | plan R7 | Meta | 1.4.25 (changelog) | proprietary (no public repo found) | closed | unconfirmed | yes per Harbor: `muse exec --base-url` / `MUSE_CODE_BASE_URL`, OpenAI Responses only (Harbor muse_code.py); not found in Meta's docs — confirm with `muse exec --help` | `muse exec` (https://dev.meta.ai/docs/muse-code) | yes (muse-code) | analysable, black box — endpoint flag to confirm; Responses only |
| omp (oh-my-pi) | plan R7 | can1357 | 19.2.0 | MIT | https://github.com/can1357/oh-my-pi | TS (+ Rust N-API addon) | yes: `~/.omp/agent/models.yml` providers, `api` openai-completions / openai-responses / anthropic-messages / … (https://github.com/can1357/oh-my-pi#custom-openai-compatible-providers) | `omp -p` (README) | no | analysable — pi fork; own Harbor wrapper |
| OpenWork | plan R7 | Different AI | 0.18.72 | MIT (app) + EE licence for `ee/` | https://github.com/different-ai/openwork | TS | yes (via OpenCode providers) | no: "a desktop app — not a CLI" (README) | no | Round X: desktop app with no headless mode; its agent loop is OpenCode's |
| Prime Agent | plan R7 | Prime Intellect | 0.10.5 | MIT (README; GitHub shows NOASSERTION) | https://github.com/PrimeIntellect-ai/prime-agent | Rust (+ Python REPL kernel) | yes: user `models.json` overrides the catalog (pi lineage); OpenAI-compatible chat completions (https://github.com/PrimeIntellect-ai/prime-agent/blob/main/crates/pa-models/README.md); no user-facing doc page found | `prime-agent -p` (https://docs.e2b.dev/agents/prime) | no | analysable — Rust runner; endpoint docs thin |
| Unreal Agent | plan R7 | unidentified | — | — | — | — | — | — | no | Round X: not identified as a standalone coding harness (Epic's Unreal Assistant hosts external agents over ACP: https://dev.epicgames.com/documentation/unreal-engine/run-external-ai-agents-in-the-unreal-assistant-panel-in-unreal-engine; TREE Industries' "Unreal Agent" is an editor plugin) |
| ZCode | plan R7 | Z.ai (Zhipu) | 4.0.0 | Apache-2.0 | https://github.com/zai-org/ZCode | TS | yes: model config `api.type` openai-chat-completions / openai-responses / anthropic-messages + `api.baseUrl` (https://github.com/zai-org/ZCode/blob/main/apps/zcode-cli/docs/usage/03-config.md) | `zcode --prompt … --json` (https://github.com/zai-org/ZCode/blob/main/apps/zcode-cli/docs/usage/02-cli-reference.md) | no | analysable — own Harbor wrapper |
| MiniMax Code (mcode) | addition | MiniMax | 0.7.9 (npm @minimax-ai/code) | MIT (CLI; desktop app closed) | https://github.com/MiniMax-AI/minimax-code | TS | yes: `mcode provider add --base-url`, OpenAI- or Anthropic-compatible (https://github.com/MiniMax-AI/minimax-code#2-sign-in-or-bring-your-own-api-key) | `mcode exec` (README) | yes (mcode) | analysable |
| MiMo Code | addition | Xiaomi | 0.1.17 | MIT | https://github.com/XiaomiMiMo/MiMo-Code | TS (OpenCode-style config) | yes: provider `npm: @ai-sdk/openai-compatible`, `options.baseURL` (https://github.com/XiaomiMiMo/MiMo-Code#custom-openai-compatible-endpoints) | `mimo run --format=json` (Harbor mimo.py) | yes (mimo) | analysable |
| Code Puppy | addition | Mike Pfaffenberger | 0.0.971 (PyPI) | MIT | https://github.com/mpfaffenberger/code_puppy | Python | yes: `custom_openai` / `custom_openai_responses` / `custom_anthropic` endpoints (README) | `--prompt` (Harbor code_puppy.py) | yes (code-puppy) | analysable |
| Continue CLI (cn) | addition | Continue | 1.5.47 (npm @continuedev/cli, last 2026-06-18) | Apache-2.0 | https://github.com/continuedev/continue | TS | yes: `apiBase` per model in config.yaml (https://docs.continue.dev/reference) | `cn -p` (https://docs.continue.dev/cli/headless-mode) | no | analysable — quiet since 2026-06 |
| Kimi CLI | addition | Moonshot AI | 1.52.0 (final) | Apache-2.0 | https://github.com/MoonshotAI/kimi-cli (archived 2026-09-22) | Python | yes (Harbor kimi_cli.py: Chat Completions, Anthropic) | yes (Harbor) | yes (kimi-cli) | analysable — archived, superseded by Kimi Code: not proposed |
| Letta Code | addition | Letta | 0.34.70 | Apache-2.0 | https://github.com/letta-ai/letta-code | TS (agent state on a Letta server) | yes, but the Letta server makes the model calls and BYOK endpoints must be reachable from Letta's cloud (https://docs.letta.com/letta-code/providers); self-hosted server path unconfirmed | headless mode (https://docs.letta.com/letta-code/headless/) | no | Round X: model traffic leaves from Letta's server, not the CLI; recording needs a self-hosted server (unconfirmed) |
| Devin CLI | addition | Cognition | unconfirmed | proprietary | closed | unconfirmed | no: only `DEVIN_API_KEY` to Devin's service (Harbor devin.py; vendor docs not checked) | yes (Harbor) | yes (devin) | Round X: no custom endpoint (Devin's service only) |
| Rovo Dev CLI | addition | Atlassian | unconfirmed | proprietary | closed | unconfirmed | no: built-in model list through Atlassian's AI gateway (https://support.atlassian.com/rovo/docs/switch-between-large-language-models-in-rovo-dev-cli/) | yes (Harbor) | yes (rovodev-cli) | Round X: no custom endpoint |
| Cortex Code CLI | addition | Snowflake | unconfirmed | proprietary | closed | unconfirmed | no: Snowflake account required (Harbor cortex_code.py: `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`) | yes (Harbor) | yes (cortex-code) | Round X: no custom endpoint (Snowflake Cortex only) |

## Counts

48 harnesses: **29 analysable**, **6 analysable, black box** (Claude Code, Junie, Copilot CLI, Factory Droid,
Antigravity CLI, Muse Code), **13 Round X**.

**Round X:**

| Harness | Reason |
|---|---|
| Kiro (CLI) | no custom endpoint; AWS's Kiro service only |
| IBM Bob | no documented custom endpoint (unconfirmed: the FAQ answer isn't readable) |
| Cursor CLI | no custom endpoint; Cursor's backend only |
| Amp | no custom endpoint; Amp picks the models |
| Augment Auggie | no custom endpoint; Augment's service only |
| Devin CLI (addition) | no custom endpoint; Devin's service only |
| Rovo Dev CLI (addition) | no custom endpoint; Atlassian's gateway only |
| Cortex Code CLI (addition) | no custom endpoint; Snowflake Cortex only |
| Letta Code (addition) | the Letta server makes the model calls, not the CLI; a self-hosted server path is unconfirmed |
| Zed agent | no headless mode (an open PR, #62060) |
| OpenWork | desktop app with no headless mode; its agent loop is OpenCode's |
| Roo Code | discontinued (archived 2026-05-15); VS Code extension only |
| Unreal Agent | not identified as a standalone coding harness |

## Flags worth knowing

- **Claude Code has had no readable source since 2.1.126 (2026-04-30).** The npm package now ships only a native
  binary, so the board's 2.1.300 is a black box. 2.1.125 was the last version with a plain-JS `cli.js`.
  **Corrected 2026-11-26:** 2.1.125 was never published; `cli.js` ends at **2.1.112**, and 2.1.113 is the first
  native-binary package. The binaries embed readable JS, so 2.1.300 can be read too (`research/claude-code-versions/`).
- **Grok Build is open source** (Apache-2.0, Rust), but the public repo is a snapshot of 1.0.45 (synced
  2026-09-29). The board's 1.0.77 is newer than any published source.
- **fx is written in Zig.** Fausth has no Zig engine, so its runner can't be in the original's language.
- **Crush (Go)** would need a Go runner. Rust: Codex, Grok Build, Goose, Prime Agent.
- **The pi lineage is larger than it looked.** dsh is built on pi's LLM layer (`@earendil-works/pi-ai`), omp is a pi
  fork, and Prime Agent keeps pi's `models.json`.
- **The OpenCode lineage too.** Kilo's CLI is OpenCode-based (no longer a Cline fork), and MiMo Code and OpenWork
  build on OpenCode.
- **Plan §5 corrections:** Kimi Code is TypeScript (the Python `kimi-cli` was archived 2026-09-22); OpenClaw is
  TypeScript; dsh is TypeScript; Grok Build is Rust; fx is Zig.
- **Dormant:** Aider (no release since 2025-08), Trae Agent (no push since 2026-02), Continue CLI (quiet since
  2026-06). All still analysable.
- **Proprietary licences** (private study only, never publish prompts): Claude Code, Copilot CLI, Junie, Factory
  Droid, Antigravity, Muse Code. Crush is FSL-1.1-MIT (source-available).
- **No Harbor adapter, so each needs our own wrapper:** dsh, Kilo, Factory Droid, Crush, omp, Prime Agent, ZCode,
  Continue CLI.
- **The Muse Code endpoint flag** (`muse exec --base-url`, Responses only) shows up only in Harbor's adapter, not in
  Meta's docs. Confirm it with `muse exec --help` before the round.
- Kiro CLI 3.x lets you choose between agent harness versions (V1–V3). It's interesting, but it can't be recorded.

## Proposed re-sort of plan §5 (for the user to decide)

Rounds 1–2 stay as they are: every harness in them passes. Round 3 also passes, with flags.

| Round | Harnesses | Notes |
|---|---|---|
| 1 | pi ✓, Hermes, OpenCode, mini-swe-agent | unchanged |
| 2 | Qwen Code, Kimi Code, Codex, OpenClaw | unchanged; Kimi Code's runner is TS; Codex needs Responses through the proxy |
| 3 | Grok Build, fx, DeepSeek Harness, Claude Code | unchanged. Decisions: fx's runner language (Zig has no engine); Claude Code as a black box at 2.1.300, or pinned at ≤2.1.125 for readable JS; Claude Code needs Messages through the proxy; dsh needs a Harbor wrapper |
| 4 | Gemini CLI, Cline, Aider, OpenHands | unchanged; Gemini CLI needs the Gemini shape |
| 5 | **Black boxes:** Junie, Copilot CLI, Factory Droid, Antigravity CLI, Muse Code | the closed agents with their own endpoint setting, rebuilt from recordings with the scripted model. Kiro, IBM Bob and Cursor move to Round X |
| 6 | **Lineages:** Kilo CLI, MiMo Code (OpenCode descendants); omp, Prime Agent (pi descendants); Goose | Roo Code moves to Round X; Goose stays as the Rust engine's second entry, Prime Agent its third |
| 7 | SWE-agent, Mistral Vibe, ZCode, MiniMax Code | the open-source rest, part 1 |
| 8 | Crush, Trae Agent, Code Puppy, Continue CLI | part 2; Crush needs a Go runner |
| X | Kiro, IBM Bob, Cursor CLI, Amp, Augment Auggie, Devin CLI, Rovo Dev CLI, Cortex Code CLI, Letta Code, Zed agent, OpenWork, Roo Code, Unreal Agent | reasons above; Kimi CLI isn't proposed either (archived, superseded by Kimi Code) |
