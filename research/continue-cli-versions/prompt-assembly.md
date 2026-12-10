# Continue CLI 1.5.47: prompt assembly

Source: `extensions/cli/src/systemMessage.ts`, `services/SystemMessageService.ts`, `util/loadMarkdownSkills.ts`,
`tools/*.ts` at `d3f60ba`; captures `text`, `agentsmd`, `multiline`, `wrapper`. Continue is Apache-2.0; texts below are
quoted under that licence.

## 1. One system message

`convertFromUnifiedHistoryWithSystemMessage` puts one `{"role":"system","content":…}` first; the history itself holds
no system item. `system-prompt-1.5.47.txt` (no git, no rules) and `system-prompt-1.5.47-git-agents-md.txt` (a git
repository with an untracked file and an `AGENTS.md`) are the two variants a Terminal-Bench task can produce.

`baseSystemMessage` is a **module-level template string**, so its values are fixed when the bundle is loaded:

```text
You are an agent in the Continue CLI. Given the user's prompt, you should use the tools available to you to answer the user's question.

Notes:
1. IMPORTANT: You should be concise, direct, and to the point, since your responses will be displayed on a command line interface.
2. When relevant, share file names and code snippets relevant to the query
Here is useful information about the environment you are running in:
<env>
Working directory: ${CWD}                       ← process.cwd()
Is directory a git repo: false|true             ← git rev-parse --is-inside-work-tree
Platform: linux                                 ← process.platform
Today's date: ${DATE}                           ← new Date().toISOString().split("T")[0]: the UTC date
</env>

As you answer the user's questions, you can use the following context:

<context name="gitStatus">This is the git status at the start of the conversation. Note that this status is a snapshot in time, and will not update during the conversation.

${GIT_STATUS}                                   ← "Not a git repository" | `git status --porcelain` trimmed | "Working tree clean" | "Git status not available"
</context>
```

`constructSystemMessage(mode, rules, format, headless)` then appends, in order:

1. **Commit signature** (any mode but plan, unless `CONTINUE_CLI_DISABLE_COMMIT_SIGNATURE` is set):
   `\n<context name="commitSignature">When creating commits using any CLI or tool, include the following in the commit
   message:\nGenerated with [Continue](https://continue.dev)\n\nCo-Authored-By: Continue <noreply@continue.dev>\n</context>\n`
   (plan mode would add a `planMode` context instead; `--auto` changes nothing in the prompt).
2. **Headless note** (`-p`): `\n\nIMPORTANT: You are running in headless mode. Provide ONLY your final answer to the
   user's question. Do not include explanations, reasoning, or additional commentary unless specifically requested. Be
   direct and concise.`
3. JSON-mode note only with `--format json` (not used).
4. **Rules**, if any: `\n\n<context name="userRules">` + `\n<agent file>` + (`\n\n` or `\n`) + rules joined with
   `\n\n` + `\n</context>`. The agent file is the first of `AGENTS.md`, `AGENT.md`, `CLAUDE.md`, `CODEX.md` in the
   working directory, read whole (no cap). Rules: `--rule` flags (none), the config's `rules:` (none in ours), and
   always-apply markdown rules from `<cwd>/.continue/rules/**.md` and `~/.continue/rules/**.md` (frontmatter
   `alwaysApply`, no globs/regex), de-duplicated.

The message is fetched again on each loop iteration (`services.systemMessage.getSystemMessage(mode)`), but the base
part never changes within a run, and the rules are re-read from disk: a rules file the agent writes during the run
would enter later requests (not provoked).

## 2. Host values

| Value | Where |
|---|---|
| `${CWD}` | system prompt `<env>`, the `Bash` tool description, absolute paths in results |
| git flag, `git status --porcelain` | system prompt, at start-up |
| `${DATE}` (UTC) | system prompt |
| AGENTS.md / AGENT.md / CLAUDE.md / CODEX.md, `.continue/rules` | system prompt |
| skills (`<cwd>/.continue/skills`, `<cwd>/.claude/skills`, `~/.continue/skills`, each `*/SKILL.md`) | the `Skills` tool's description (`\nname: …\ndescription: …\n` per skill, joined by JavaScript's array-to-string, so with `,` between entries) |
| `rg` on `PATH` | adds the `Search` tool |
| model name / provider | `Edit` vs `MultiEdit` (`isModelCapable`: /gemini|claude|gpt|o\d|kimi|qwen|llama|nemotron|grok|mistral/) |

## 3. The first user message: verbatim

The positional prompt goes in unchanged as `{"role":"user","content":"<task>"}` (checked with a multi-line task with
quotes, tabs and a backslash: identical). No `<context>` items are attached in headless mode. `--prompt` flags (not
used) would add text to it; piped stdin (not used: our stdin is `/dev/null`) would too.

## 4. Later user messages

Only after compaction: the summary request appends Continue's `COMPACTION_PROMPT` as a user message, and a run that
would stop right after a compaction gets `{"role":"user","content":"continue"}` (`compaction.md`).
