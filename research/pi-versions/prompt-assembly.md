# pi: how the system prompt is assembled (1.2.0, 1.5.2, 1.6.0)

Source: `packages/coding-agent/src/core/system-prompt.ts` (`buildSystemPromptSections`), `core/agent-session.ts`
(`_rebuildSystemPrompt`, `_preparePromptAndToolLoadout`), `core/resource-loader.ts` (context files),
`core/skills.ts` (`formatSkillsForPrompt`), `packages/ai/src/utils/text.ts` (`getSystemMessageText`). Tags `v1.2.0`,
`v1.5.2`, `v1.6.0` of github.com/earendil-works/pi. The rendered default prompts are in `system-prompt-<version>.txt`;
`system-prompt.diff` is their diff.

## Structure

The prompt is a set of named sections held on a transcript `system` message (`content: ""`, `sections: {...}`).
For the request, `getSystemMessageText` joins `content` and the non-null section texts with `"\n\n"`, dropping empty
parts. Section order (insertion order of an object):

| Section | Present when | Text |
|---|---|---|
| `preamble` (untagged) | always | the fixed opening sentence, or the whole custom prompt (`--system-prompt`, `SYSTEM.md`) |
| `<tools>` | no custom prompt | `- <name>: <promptSnippet>` per selected, declared tool with a snippet, then a blank line and a fixed tail sentence. `(none)` if no tool has a snippet. |
| `<rules>` | no custom prompt | bullets, deduplicated by trimmed text: (1) `Use bash for file operations like ls, rg, find` when bash is selected and none of grep/find/ls is; (2) each selected tool's `promptGuidelines` in tool order; (3) extension `promptGuidelines`; (4) `Be concise in your responses`; (5) `Show file paths clearly when working with files` |
| `<docs>` | no custom prompt | pi's own docs paths (`${PKG}` = install dir of `@earendil-works/pi-coding-agent`, from `PI_PACKAGE_DIR` or the bundle's location) |
| `<addendum>` | `--append-system-prompt`, `APPEND_SYSTEM.md` in the agent dir (or project `.pi/` if trusted) | joined with `\n\n` |
| `<project_context>` | context files found | `Project-specific instructions and guidelines:` then, per file, `<project_instructions path="<abs path>">\n<content>\n</project_instructions>`, all joined with `\n\n` |
| `<skills>` | skills loaded and `read` (or `bash`) selected | see below |
| `<cwd>` | always | the working directory with `\` replaced by `/` |
| custom sections | extensions | `<name>\n...\n</name>` |

Each non-preamble section is wrapped as `<name>\n<text>\n</name>`.

With a custom prompt (`--system-prompt` or `SYSTEM.md`), `tools`, `rules` and `docs` are left out entirely; the
custom text becomes the preamble.

**Not in the prompt in any of the three versions:** the date, the OS, the shell, the model name, git status. (Checked by
source and by searching the shipped bundles; the only "current date" string in them is inside a vendored
highlight.js grammar.) The model can learn session details through the bash tool's environment: `PI_SESSION_ID`,
`PI_SESSION_FILE`, `PI_PROVIDER`, `PI_MODEL`, `PI_REASONING_LEVEL` are set for each command (the rules bullet tells the
model so).

## Default prompt in print mode (no context files, no skills)

Default tools `read, bash, edit, write` (`DEFAULT_TOOL_NAMES`, same in all three). Rendered texts:
`system-prompt-1.2.0.txt`, `system-prompt-1.5.2.txt`, `system-prompt-1.6.0.txt`. Every literal string in them was
checked against the shipped npm bundle of that version (`gen.py` reports 0 missing).

**1.5.2 and 1.6.0 are byte-identical.** 1.2.0 differs in four places (changelog 1.5.0: "Tightened system prompt"):

1. preamble sentence;
2. the tail of `<tools>` ("In addition to the tools above, you may have access to other custom tools depending on the
   project." vs "Additional tools may be available.");
3. the edit tool's guidelines in `<rules>` (four bullets in 1.2.0, two in 1.5.2/1.6.0);
4. `<docs>`: first line ("about pi itself" vs "about the harness itself"), "pi packages" vs "packages", and the last two
   bullets replaced by one.

## Context files (AGENTS.md)

`loadProjectContextFiles` (unchanged in substance across the three; 1.5.x only made path comparisons
case-insensitive on Windows):

- First the agent dir (`PI_CODING_AGENT_DIR`, default `~/.pi/agent`; Harbor sets `/tmp/harbor-pi-agent`), then every
  directory from the filesystem root down to the cwd (outermost first).
- In each directory the first existing regular file of `AGENTS.override.md`, `AGENTS.md`, `AGENTS.MD`, `CLAUDE.md`,
  `CLAUDE.MD` is taken, BOM stripped, content verbatim.
- A linked git worktree's file shadows the main repo's copy.
- Not gated by project trust; `--no-context-files` turns it off.

## Skills

Discovered from `<agentDir>/skills`, `~/.agents/skills`, project `.pi/skills` and `.agents/skills` in the cwd and its
ancestors up to the git root (project ones are trust-gated), plus `--skill` paths. A fresh container normally has none.
When present, the `<skills>` section is:

```
The following skills provide specialized instructions for specific tasks.
Use the read tool to load a skill's file when the task matches its description.
<path rule>

<available_skills>
  <skill>
    <name>…</name>
    <description>…</description>
    <location>…/SKILL.md</location>
  </skill>
</available_skills>
```

`<path rule>` differs:

- 1.2.0: `When a skill file references a relative path, resolve it against the skill directory (parent of SKILL.md / dirname of the path) and use that absolute path in tool commands.`
- 1.5.2, 1.6.0: `Resolve relative paths against the skill's directory (parent of SKILL.md). Use absolute paths in tool calls.`

## Later system messages

Section changes during a session (for example after `/reload`, or an extension changing tools) are appended as new
`system` messages carrying only the changed sections. For a custom openai-completions model
(`supportsMidConvoSystemMessages` false by default) they are folded into the leading system message, so the request
always has one system message with the current full prompt. In a single `--print` run with default settings nothing
changes the prompt after the first request.

## First user message

`[{"type":"text","text": <stdin content><@file text><first CLI message>}]` (parts concatenated with no separator;
`cli/initial-message.ts`, identical in all three). It is sent as a content array, not a string. If images are
attached, resize hints are appended to the text after `\n\n`.
