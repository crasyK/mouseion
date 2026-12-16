# Licences and attribution

Mouseion's own code (`lib/`, `tools/`, `proxy/`, `harbor_ext/`, the checks and wrappers we wrote) is MIT, see
`LICENSE`. Each entry under `harnesses/<entry>/<version>/` is a derivative of an open-source harness: its harness
files carry the original's model-facing texts and its runner ports the original's request logic. Each entry
stays under its original's licence; the licence text and any NOTICE are in the entry's folder, and its `NOTES.md`
opens with the attribution. The `research/<entry>-versions/` folders quote the same originals under the same terms.

| Entry | Version | Original | Licence | Files in the entry folder | Provenance note |
|---|---|---|---|---|---|
| agentlab | 0.4.2 | AgentLab (ServiceNow) | Apache-2.0 | UPSTREAM-LICENSE |  |
| aide | 0.2.2 | AIDE (Weco AI) | MIT | UPSTREAM-LICENSE |  |
| aider | 0.86.2 | Aider | Apache-2.0 | UPSTREAM-LICENSE |  |
| browser-use | 1.0.12 | browser-use | MIT | UPSTREAM-LICENSE |  |
| chatdev | 2.2.0 | ChatDev (OpenBMB) | Apache-2.0 | UPSTREAM-LICENSE |  |
| cline | 3.0.75 | Cline CLI | Apache-2.0 | UPSTREAM-LICENSE |  |
| code-puppy | 0.0.971 | Code Puppy (with code-puppy-plugins) | MIT | UPSTREAM-LICENSE, UPSTREAM-LICENSE-plugins |  |
| codex | 0.162.1 | OpenAI Codex CLI | Apache-2.0 (and MIT for Ratatui-derived code) | UPSTREAM-LICENSE, UPSTREAM-NOTICE |  |
| continue-cli | 1.5.47 | Continue CLI (`cn`) | Apache-2.0 | UPSTREAM-LICENSE |  |
| dbgpt | 0.8.3 | DB-GPT | MIT | UPSTREAM-LICENSE |  |
| deerflow | 2.2.0 | DeerFlow (ByteDance) | MIT | UPSTREAM-LICENSE |  |
| dr-tulu2 | 9ef5fd0 | DR Tulu 2 (AI2) | Apache-2.0 | UPSTREAM-LICENSE |  |
| dsh | 0.2.2-rc.1 | DeepSeek dsh | MIT | UPSTREAM-LICENSE |  |
| fx | 0.0.16 | fx | Apache-2.0 | UPSTREAM-LICENSE |  |
| gemini-cli | 0.71.1 | Google Gemini CLI | Apache-2.0 | UPSTREAM-LICENSE |  |
| goose | 1.61.1 | Goose (Block) | Apache-2.0 | UPSTREAM-LICENSE |  |
| gpt-researcher | 3.8.0 | GPT-Researcher | Apache-2.0 | UPSTREAM-LICENSE |  |
| hermes | 0.22.6 | Hermes Agent (Nous Research) | MIT | UPSTREAM-LICENSE |  |
| kilo | 7.8.32 | Kilo CLI | MIT | UPSTREAM-LICENSE | yes |
| kimi-code | 2.2.0 | Kimi Code (Moonshot AI) | MIT | UPSTREAM-LICENSE | yes |
| little-coder | 1.20.0 | little-coder | Apache-2.0 | UPSTREAM-LICENSE, UPSTREAM-NOTICE |  |
| mimo-code | 0.1.17 | MiMo Code (Xiaomi) | MIT, with Xiaomi's use restrictions | UPSTREAM-LICENSE, USE_RESTRICTIONS.md | yes |
| mini-swe-agent | 2.4.6 | mini-swe-agent | MIT | UPSTREAM-LICENSE.md |  |
| minimax-code | 0.7.10 | MiniMax Code | MIT (third-party parts keep their own terms, see UPSTREAM-LICENSE-STATUS.md) | UPSTREAM-LICENSE, UPSTREAM-NOTICE, UPSTREAM-LICENSE-STATUS.md |  |
| mistral-vibe | 3.1.5 | Mistral Vibe | Apache-2.0 | UPSTREAM-LICENSE |  |
| nod | 0.10.11 | Nod (n8n) | Apache-2.0 | UPSTREAM-LICENSE, UPSTREAM-NOTICE |  |
| omp | 19.2.1 | omp | MIT | UPSTREAM-LICENSE |  |
| open-deep-research | 1b7d2e8 | Open Deep Research (LangChain) | MIT | UPSTREAM-LICENSE |  |
| openclaw | 2026.11.1 | OpenClaw | MIT | UPSTREAM-LICENSE |  |
| opencode | 2.2.7 | OpenCode | MIT | UPSTREAM-LICENSE | yes |
| openhands-sdk | 1.64.1 | OpenHands software-agent-sdk | MIT | UPSTREAM-LICENSE |  |
| pi | 1.5.2 | pi | MIT | UPSTREAM-LICENSE |  |
| pine | 0.85.0 | pine | MIT | UPSTREAM-LICENSE |  |
| pr-agent | 0.51.0 | PR-Agent | MIT | UPSTREAM-LICENSE |  |
| prime-agent | 0.10.5 | Prime Agent (Prime Intellect) | MIT | UPSTREAM-LICENSE |  |
| prospero | 0.24.0 | Prospero | Unlicense (public domain) | UPSTREAM-LICENSE |  |
| qwen-code | 0.25.2 | Qwen Code | Apache-2.0 | UPSTREAM-LICENSE | yes |
| rd-agent | 1.0.0 | R&D-Agent (Microsoft) | MIT | UPSTREAM-LICENSE |  |
| stagehand | 4.5.0 | Stagehand (Browserbase) | MIT | UPSTREAM-LICENSE |  |
| storm | 1.1.1 | STORM (Stanford OVAL) | MIT | UPSTREAM-LICENSE |  |
| swe-agent | 3ea751c | SWE-agent | MIT | UPSTREAM-LICENSE |  |
| trae-agent | e839e55 | Trae Agent (ByteDance) | MIT | UPSTREAM-LICENSE |  |
| vanna | 2.0.2 | Vanna | MIT | UPSTREAM-LICENSE |  |

Provenance note: some of the upstream's model-facing texts match texts of Anthropic's Claude Code; they are
published here as the upstream publishes them, under its licence. MiMo Code's use restrictions
(`harnesses/mimo-code/0.1.17/USE_RESTRICTIONS.md`) apply to that entry as to MiMo Code itself.

Third-party files vendored inside entries keep their own notices: `little-coder/1.20.0/skills/` (Apache-2.0, with
its LICENSE and NOTICE), `continue-cli/1.5.47/LICENSE-continue.txt`.

Native harnesses (no original): `harnesses/chess-legal-first/` was written for Fausth (its spec §2 example up to
0.7.7) and is MIT like Mouseion's own code (`LICENSE`); it carries no upstream licence.

## Site

The icons in `site/octicons.json` are [GitHub Octicons](https://github.com/primer/octicons), MIT, Copyright (c) GitHub Inc.
