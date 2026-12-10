// Dump OpenCode's compaction prompts from its own module (no network: block.ts preloaded).
//   bun --preload ./block.ts dump_compaction.ts <repo> > compaction-prompts-2.2.7.json
const repo = process.argv[2]
const m = await import(`${repo}/packages/core/src/session/compaction.ts`)
const src = (await import("node:fs")).readFileSync(`${repo}/packages/core/src/session/compaction.ts`, "utf8")
const nudge = /const NUDGE =\s*\n\s*"([^"]*)"/.exec(src)![1]
const first = m.buildPrompt(false)
const update = m.buildPrompt(true)
const headings = first.split("\n").filter((l: string) => l.startsWith("##"))
console.log(JSON.stringify({ first, update, nudge, headings }))
