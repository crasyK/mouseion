# Goose 1.61.1: how the prompt is built

Sources: `crates/goose/src/agents/prompt_manager.rs`, `crates/goose/src/prompts/*.md` (system template), the platform
extensions (`crates/goose/src/agents/platform_extensions/{analyze,developer,todo,summon,…}`), the recipe loader
(`goose-cli`), turn context (`agents/` "turn-context" builders). `system-prompt-1.61.1.txt` is run `s1`'s system
message.

## The system message (3,978 chars, static)

In order:

1. Identity: "You are a general-purpose AI agent called goose, created by AAIF (Agentic AI Foundation). …"
2. `# Turn Context`: what the `<turn-context>` block is and how to use `<turn-budget>`.
3. `# Response Guidelines`: "Use Markdown formatting for all responses."
4. `# Additional Instructions:` then `# Skills` (bundled skills: `goose-doc-guide`, `web-search`), then **the recipe's
   `instructions`** ("You are given a task and you need to complete it. Act autonomously. …", Harbor's text).
5. `# Extensions`: the dynamic-extension paragraph, then one `## <name>\n\n### Instructions\n…` section per active
   extension that has instructions: **analyze, developer, todo** (in that order).

No date, cwd, OS, shell or user name: **no host values** in the system message. (Without a recipe, the recipe
paragraph is absent.)

## Which extensions a Harbor run enables

`config.yaml` (Harbor's `configure()`): `developer` (builtin), `todo` (platform), `summon` (platform), all enabled.
Recipe: `developer` (builtin), `todo` (platform). Platform extensions with `default_enabled: true` in
`platform_extensions/mod.rs`: analyze, apps, extension manager, scheduler (hidden), summon, developer, top-of-mind.

Observed result (`s1`): instructions for **analyze, developer, todo**; tools **analyze** (analyze), **edit, read_image,
shell, tree, write** (developer, unprefixed), **load_skill** (summon, unprefixed), **todo__todo_write** (todo,
prefixed). So the recipe's list plus the always-on `analyze` and `summon` (its `load_skill`); apps, extension manager
and top-of-mind contribute nothing here. The exact merge of config and recipe extension lists is to be read in
phase 2 (`goose-cli` recipe → session extensions).

## The first user message

```text
<recipe prompt = the task>
<turn-context>
<current-time>YYYY-MM-DD HH:MM:00 +00:00</current-time>
<working-directory><cwd></working-directory>

Current tasks and notes:
(none)

</turn-context>
```

One string (`content` is a plain string, not parts). The time has **minute precision** (seconds zeroed). After a
`todo__todo_write`, the next request carries an extra user message with a fresh `<turn-context>` whose notes section
reads `Planning notes (for your reference; items need not be closed out):\n- [ ] step one`. A `<turn-budget>` element
appears when `--max-turns` is set [source; not set by Harbor unless `max_turns` is given].

## Host values

| Where | Value |
|---|---|
| first user message, every turn-context message | `<current-time>` (UTC, minute), `<working-directory>` |
| tool results | spill paths `/tmp/.tmpXXXXXX/stdout-N` (`tool-results.md`) |
| header | `agent-session-id: YYYYMMDD_N` (date + per-day counter of the sessions DB) |

## Context files

Run `r2` (git repo + `AGENTS.md` "Use tabs."): the system message gains, at its end (after the todo section),

```text


### Project Hints
These are hints for working on the project in this directory.
Use tabs.
```

(the file's text without its path). Nothing else changes. (`.goosehints` files are Goose's own hint files; not tried.)
