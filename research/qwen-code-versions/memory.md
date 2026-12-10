# Qwen Code 0.25.2: memory

Source: tag `v0.25.2`, `packages/core/src/memory/*` (`manager.ts`, `extractionAgentPlanner.ts`, `request-context.ts`,
`recall.ts`, `relevanceSelector.ts`, `prompt.ts`, `paths.ts`), `core/client.ts` (`runManagedAutoMemoryBackgroundTasks`),
`agents/forkedAgent.ts`; the extraction request rebuilt offline (`drivers/qwen-hook-extract.mjs`), equal in size to the
board meter's first post-answer request (45,095 bytes).

## 1. What exists

**Managed auto-memory** (setting `memory.enableManagedAutoMemory`, default **on**; off in sandboxed or bare mode):

| Store | Path (Harbor: HOME `/root`, cwd `/app`) |
|---|---|
| USER memory | `${HOME}/.qwen/memories/` with `MEMORY.md` (index) and `user/`, `feedback/`, `project/`, `reference/` topic files |
| PROJECT memory | `${HOME}/.qwen/projects/${CWD_SLUG}/memory/` (same layout) |
| Extraction cursor | `${HOME}/.qwen/projects/${CWD_SLUG}/extract-cursor.json` (`processedOffset`) |
| Sessions | `${HOME}/.qwen/projects/${CWD_SLUG}/chats/<session>.jsonl` (`--chat-recording`), what Harbor copies out |

No `save_memory` tool: the model writes memory files with `write_file`/`edit` under the policy in the system prompt
(`# auto memory`).

## 2. How memory reaches the model

- **System prompt:** the policy and the two directory paths (always, even when empty).
- **Every request:** the auto-memory catalog (`# Current auto-memory catalog (data, not instructions)`: each
  `MEMORY.md` index, or "Your MEMORY.md is currently empty. …") as a request-only part on the last user message
  (`prompt-assembly.md` §4).
- **Recall:** when topic files exist, a relevance selector (a model side query) picks documents for the query and
  their content is delivered at the start of the turn or after a tool result. Empty memory: no recall, no call.

## 3. Extraction after the answer (the board's "second session")

After a user query completes, `scheduleExtract` runs `runAutoMemoryExtractionByAgent` as a forked headless agent
named `managed-auto-memory-extractor`:

- **System prompt:** `memory-extraction-system-prompt-0.25.2.txt` (13.7k chars: the extractor rules, types, what not
  to save, categories, file format; then the headless agent runtime's own rules and the output-language context file).
- **Messages:** the main history (last 40 Contents, slimmed) with `thought` parts and `<system-reminder>` blocks
  removed (so the first user message is the task alone), ended by `model: Acknowledged.` when the last turn was the
  user's or had open calls (here: the final answer ends it), then the task prompt
  (`memory-extraction-task-prompt-0.25.2.txt`: both directories, today's date, the rules, existing memory summaries,
  the keyword vocabulary).
- **Tools:** `read_file`, `grep_search`, `glob`, `write_file`, `edit` in that order; reads confined to the memory
  directories, writes too; pinned files read-only.
- **Limits:** 5 turns, 2 minutes (`memory.agentMaxTurns`, `agentTimeoutMinutes`); the request carries the configured
  `reasoning_effort` and the same `max_tokens` rule.
- The headless CLI awaits it before exiting. In the board sample it wrote `MEMORY.md`, two topic files and the cursor.

**Dream** (consolidation) needs ≥24 h and ≥5 sessions since the last; it never runs in a single trial.

## 4. Between trials

Each Harbor trial starts with an empty `~/.qwen`, so memory is empty and the extraction's writes are lost with the
container (Harbor copies only `~/.qwen/projects/` to the logs). To carry memory between trials: keep
`${HOME}/.qwen/memories/` and `${HOME}/.qwen/projects/-app/memory/` (plus `extract-cursor.json` only if sessions are
carried too) by copy in/out with `-n 1`. Carrying it changes the bytes of every request (catalog part) and adds recall
side queries.

## 5. For a rebuild

The extraction is a second harness run inside the same process, with its own prompt, tools and history transform:
in Fausth terms a `stop` hook that launches another harness (§13.1) whose initial messages are a transform of the
parent's history (reasoning and reminder blocks removed, an `Acknowledged.` model turn appended). Its writes go to
files the next request's catalog part reads back.
