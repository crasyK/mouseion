# Gemini CLI 0.71.1: how the prompt is assembled

Source: tag `v0.71.1`, `packages/core/src/prompts/promptProvider.ts` (composition), `prompts/snippets.ts` (the texts
for "modern" models; `snippets.legacy.ts` for others), `utils/environmentContext.ts` (the session context),
`core/client.ts` (`startChat`, `updateSystemInstruction`), `config/memory.ts`. Every byte in the `.txt` files was
produced by the shipped bundle offline (README §Method), not re-typed.

## 1. Where the prompt lives

| Place | What | Size (regex-log, Harbor, empty `/app`) |
|---|---|---|
| `systemInstruction` (`{"parts":[{"text":…}],"role":"user"}`) | identity, mandates, sub-agents, skills, hook context, workflows, operational guidelines, git section, global memory | 30,207 chars with placeholders (`system-prompt-0.71.1.txt`) |
| `contents[0]` (role `user`), **part 0** | `<session_context>`: date, OS, project temp dir, workspace directories, directory tree, project/extension memory | 387 chars empty cwd (`first-user-message-0.71.1.txt`) |
| `contents[0]`, **part 1** | the task text verbatim (Harbor's `--prompt=`), unless `@` inclusion changes it | 1,021 chars |

The session context is the chat's initial history (a `user` turn of its own, `getInitialChatHistory`); the task is the
first message. On the wire the two consecutive `user` turns are merged into one content with two parts
(`coalesceConsecutiveRoles`, `geminiChat.ts:2209`).

## 2. The system instruction (`PromptProvider.getCoreSystemPrompt`)

Which text set: `supportsModernFeatures(model)` is true for Gemini 3 models **and for any custom model id**
(`isCustomModel`), so `kit.glm-5.3-flash` gets the modern snippets (`snippets.ts`) and **no Final Reminder**. Sections in
order, as rendered for `--prompt` (non-interactive), approval mode YOLO, 15 tools, 2 skills, 3 sub-agents:

1. **Preamble:** `You are Gemini CLI, an autonomous CLI agent specializing in software engineering tasks. You are
   currently operating in **YOLO** mode. …` (`interactive` → "an interactive CLI agent"; mode Default/Plan/YOLO/Auto-Edit).
2. **`# Core Mandates`**: `## Security & System Integrity` (credential protection, source control, untrusted data in
   `<untrusted_context>`), `## Context Efficiency:` (with `<estimating_context_usage>`, `<guidelines>`, `<examples>`),
   `## Engineering Standards` (contextual precedence of `GEMINI.md`, conventions, types, design patterns, libraries,
   technical integrity, expertise & intent, proactiveness, testing, user hints, ambiguity), **`## Topic Updates`** (the
   `update_topic` narration rules, on because `update_topic` is declared), do-not-revert, skill guidance, and the
   **Non-Interactive Environment** bullet (headless only).
3. **`# Available Sub-Agents`** (only when `invoke_agent` is declared): strategic orchestration text and
   `<available_subagents>` with `codebase_investigator`, `cli_help`, `generalist` (name + description).
4. **`# Available Agent Skills`** (only with skills): `<available_skills>` with `<name>`, `<description>`, `<location>`
   for the two built-in skills `skill-creator` and `antigravity-support`, located in the npm package
   (`${PKG}/bundle/builtin/<skill>/SKILL.md`). Harbor's `experimental.skills: true` keeps skills on; Harbor's
   `skills_dir` would add `~/.gemini/skills/*`.
5. **`# Hook Context`** (hooks system on by default).
6. **`# Primary Workflows`**: `## Development Lifecycle` (Research → Strategy → Execution, names `grep_search`, `glob`,
   `read_file`, `enter_plan_mode`, `replace`, `write_file`, `run_shell_command`), validation paragraph, strategic
   re-evaluation, `## New Applications`.
7. **`# Operational Guidelines`**: `## Tone and Style`, `## Security and Safety Rules`, `## Tool Usage` (response rules
   after `functionResponse`, post-edit rules, parallelism with `wait_for_previous`, collisions, shell, background,
   interactive commands, **Instruction and Memory Files** naming `${HOME}/.gemini/tmp/<slug>/memory/MEMORY.md` and
   `${HOME}/.gemini/GEMINI.md`, confirmation protocol), `## Interaction Details` (`/help`, `/bug`).
8. **Only in a git repository** (`isGitRepository(process.cwd())`): `# Git Repository` (+1,666 chars,
   `system-prompt-0.71.1-git.txt`).
9. **User memory** (`renderFinalShell` → `renderUserMemory`): global `~/.gemini/GEMINI.md` as `<global_context>` and the
   private project `MEMORY.md` as `<user_project_memory>`; empty in a fresh trial, so nothing is appended.

Then `\n{3,}` collapses to `\n\n`. **If a topic is active** when the instruction is (re)built, `\n\n[Active Topic:
<title>]` is appended; the instruction is rebuilt only on memory or approval-mode changes and after a compression
(`startChat`), never after `update_topic` itself, so a headless run normally keeps one constant instruction.

`GEMINI_SYSTEM_MD` (or `.gemini/system.md`) would replace the composition with a template file; not set by Harbor.

**Host values in the system instruction:** `${PKG}` (the npm package root: in Harbor
`/root/.nvm/versions/node/v22.<x>.<y>/lib/node_modules/@google/gemini-cli`, so the installed Node version leaks into the
prompt), `${HOME}` (twice), the project slug (`app` for `/app`: the cwd's basename registered in
`~/.gemini/projects.json`), the git section, global memory.

## 3. The session context (`getEnvironmentContext`)

```text
<session_context>
This is the Gemini CLI. We are setting up the context for our chat.
Today's date is ${DATE} (formatted according to the user's locale).
My operating system is: linux
The project's temporary directory is: ${HOME}/.gemini/tmp/app
- **Workspace Directories:**
  - ${CWD}
- **Directory Structure:**

Showing up to 200 items (files + folders).

${CWD}/
<tree>

<session memory>
</session_context>
```

- `${DATE}`: `new Date().toLocaleDateString(undefined, {weekday:'long', year:'numeric', month:'long', day:'numeric'})`,
  e.g. `Thursday, November 26, 2026` (locale of the container; Harbor's images are `en-US`/C).
- The tree (`getFolderStructure`, `utils/getFolderStructure.ts`): up to 200 entries, `├───`/`└───` connectors, folders
  with `/`, ignored or truncated folders as `name/...` (`.git/...`); when anything is elided the header line gains
  `Folders or files indicated with ... contain more items not shown, were ignored, or the display limit (200 items) was
  reached.` (`first-user-message-0.71.1-files.txt`). Terminal-Bench `/app` contents differ per task: **the host must
  produce the same listing**, ignore rules (`.gitignore`, `.geminiignore`) included.
- Session memory (`config.getSessionMemory()`, tier 2): extension and **project** `GEMINI.md` contents (the workspace's
  own `GEMINI.md`); empty here, leaving a blank line before `</session_context>`.

The whole thing is `.trim()`-ed, so the text starts at `<session_context>` and ends at `</session_context>`.

## 4. What moves between requests

Nothing in the prefix, in the normal headless case: the system instruction and the session context stay constant;
`contents` grows append-only **until** a history rewrite happens (`tool-results.md` §4: masking past ~80k estimated
tool tokens, collapsing past 256 KB of history) or a compression replaces the history. The tools array is re-set per
turn (`setTools(modelToUse)`) but stays the same for one model.

## 5. What a run's prompt depends on

- **Interaction mode** (`--prompt` → non-interactive; ACP and interactive differ in preamble and bullets) and **approval
  mode** (`--yolo` → "YOLO").
- **Model id:** modern vs legacy snippets; tool family (`gemini-3` vs `default-legacy` tool descriptions,
  `tools/definitions/model-family-sets/`): `kit.glm-5.3-flash` gets modern snippets and the `default-legacy` tool set.
- **Declared tools:** sub-agents section, workflow names, topic narration (all gated on the registry).
- **Git repository** at the cwd; **files** in the cwd (tree), `GEMINI.md` files (global → system, project →
  session context, subdirectory → JIT in tool results), skills.
- **Not** the base URL or the effort: the no-effort render has the same system instruction and tools.

## 6. Kept from Gemini CLI by Qwen Code

See `lineage-qwen.md`.
