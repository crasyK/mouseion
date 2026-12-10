# Gemini CLI 0.71.1 and Qwen Code 0.25.2: what the fork kept and what each side changed

Qwen Code forked Gemini CLI in mid-2025 (`research/qwen-code-versions/prompt-assembly.md` §6: 297 of Qwen's 981 core
source files still carry Google's header). The plan calls them a lineage pair. Compared here: Gemini CLI at 0.71.1
(2026-11-24) against Qwen Code at 0.25.2 (2026-10-15, the board's), both as a headless Harbor run sees them. "Kept"
means still alike in both today; "Gemini changed" means Gemini moved away from what Qwen inherited; "Qwen changed"
means Qwen's own departures. Sources: this folder and `research/qwen-code-versions/`.

## 1. Shared skeleton (kept by both)

| Part | Both |
|---|---|
| Internal model | Gemini `Content`/`parts` history, `functionCall`/`functionResponse` parts with `{output}` / `{error}` responses, `thought` parts |
| Environment preamble | `This is the <Gemini CLI / Qwen Code>. We are setting up the context for our chat.` + `Today's date is …` + `My operating system is: …` + the working directory and a folder tree from `getFolderStructure` (`├───`/`└───`, `name/...` for elided folders) |
| Core tool names | `run_shell_command`, `read_file`, `write_file`, `glob`, `grep_search` (Gemini renamed its own `search_file_content` to `grep_search`, as Qwen had) |
| Shell result layout | `Output: …` / `Error: …` / `Exit Code: …` / `Signal: …` / `Process Group PGID: …` lines (Gemini dropped `Command:`/`Directory:` and the `(none)` fillers, see §2) |
| System prompt skeleton | `# Core Mandates`, `# Primary Workflows` with `## New Applications`, `# Operational Guidelines`, `# Git Repository` (only in a repo) |
| Next-speaker check | present, off by default (`skipNextSpeakerCheck: true`) in both |
| Local loop detection | identical tool calls / repeated content chunks |
| Chat recording | session files under the CLI's home dir |
| Clearcut-style usage telemetry | Gemini to Google, Qwen to Aliyun RUM; neither through the model endpoint |

## 2. What Gemini changed since the fork (Qwen still has the older form)

| Area | Gemini CLI 0.71.1 | Qwen Code 0.25.2 (inherited form, or its own) |
|---|---|---|
| Preamble wrapper | `<session_context>…</session_context>`, adds the project temp dir and `Workspace Directories`; up to **200** items | a `<system-reminder>` part, up to 20 items, no temp dir |
| Identity | `You are Gemini CLI, an autonomous CLI agent … operating in **YOLO** mode.` | `You are Qwen Code, a non-interactive CLI agent developed by Alibaba Group …` |
| New prompt sections | `## Context Efficiency`, `## Topic Updates` (`update_topic`), `# Available Sub-Agents`, `# Available Agent Skills`, `# Hook Context`, Research → Strategy → Execution lifecycle, memory-tier routing rules | Qwen's own: tool-guidance gating, examples per model notation, "Executing actions with care", output-language file, auto-memory policy |
| Final Reminder | dropped for modern/custom models | kept |
| Shell result | wrapped in `<untrusted_context>`; only non-default lines | all lines with `(none)`/`(empty)` fillers, `Command:` and `Directory:` first |
| Edit tool | `replace` (old/new string), LLM fixer off by default | renamed `edit` |
| History rewrites | tool-output **masking** (random file names) and **collapsing** past 256 KB | Qwen: the request-only memory catalog that moves every request; idle micro-compaction |
| Compression | `<state_snapshot>` summary **plus a probe request**, threshold 50% of 1,048,576 | Qwen replaced it: full-history `<analysis>` summary with file restoration and a cache-sharing form |
| Loop detection | adds an **LLM check** from turn 30 (to `gemini-3-flash-preview`) | local only |
| Thought signatures | synthetic `skip_thought_signature_validator` on each model turn's first call | none (Chat Completions has no signatures) |
| Memory | GEMINI.md tiers + private `MEMORY.md`, no `save_memory` tool; auto-memory only in ACP | Qwen's managed auto-memory with a post-answer extraction agent (every headless run) |
| Model routing | router with classifier/Gemma strategies (bypassed by an explicit model) | none |

## 3. What Qwen changed that Gemini never had

| Area | Qwen Code | Gemini CLI |
|---|---|---|
| Wire | OpenAI Chat Completions as the main route (`openaiContentGenerator/`): Gemini `Content` converted to messages; user content as part arrays; tool results as tool messages; **reasoning replayed** as `reasoning_content` | generateContent only; thoughts dropped from history |
| Tools | `tool_search` / `tool_call` bridge to 18 deferred tools; `skill`, `notebook_edit` | 15 tools declared directly; `invoke_agent`, `activate_skill`, `update_topic`, background-process tools, web tools via Gemini side requests |
| `max_tokens` | per request from usage (`min(ceiling, window − prompt − margin)`) | never sent |
| First user message | six parts: skills list, environment, deferred-tool catalog, date reminder, task, memory catalog | two parts: session context, task |
| Post-answer work | memory-extraction session before exit | nothing after the last reply |

## 4. For the rebuilds

A Gemini CLI rebuild and a Qwen Code rebuild can share the neutral history logic (Gemini `Content` turns, function
response envelopes, the folder-tree host value) but not the wire: Gemini's goes out as generateContent, Qwen's as
Chat Completions with its own converter. The diff between the two entries' `harness.yaml` files will mostly be prompt
texts and tool sets; the structural differences are Gemini's request-time rewrites (masking, collapsing, signatures)
against Qwen's moving memory catalog and post-answer agent.
