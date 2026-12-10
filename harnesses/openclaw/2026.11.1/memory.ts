// OpenClaw's memory index as far as it reaches the model endpoint: the start-up sync that embeds the workspace's
// memory files (extensions/memory-core, packages/memory-host-sdk/src/host/markdown-chunks.ts chunkMarkdown,
// manager-index-preparation.ts) and sends `POST <baseUrl>/embeddings` with the provider's key
// (extensions/openai/embedding-provider.ts). MIT License, Copyright (c) 2026 OpenClaw Foundation.
//
// What a Harbor trial sees (driver scenarios, KIT's answer 500 to text-embedding-3-small): at session start the
// watcher's first pass indexes USER.md (the template `openclaw setup` wrote; MEMORY.md and memory/**/*.md when the
// task directory has them), chunked per entry, all chunks in one request; three attempts ("embeddings retryable
// error; retrying in ~500ms", "~1s"), then "sync failed" and keyword search. After that failure no later sync
// embeds again ("no vector dimensions resolved"): a MEMORY.md written mid-run is indexed without a request.
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const CHARS_PER_TOKEN = 4;
const CHUNKING = { tokens: 400, overlap: 80 };
// normalization-core/cjk-chars.ts weighs CJK characters more; only ASCII and other scripts are ported exactly.
const CJK = /[　-〿぀-ヿ㐀-䶿一-鿿가-힯豈-﫿]/u;
const est = (s: string) => (CJK.test(s) ? [...s].reduce((n, ch) => n + (CJK.test(ch) ? CHARS_PER_TOKEN : ch.length), 0) : s.length);

type Kind = "entry" | "section";
const kindOf = (line: string): Kind | undefined => line.startsWith("- ") ? "entry" : /^#{1,6}(?:\s|$)/u.test(line) ? "section" : undefined;

function* entrySpans(lines: string[]): Generator<{ start: number; end: number; kind: Kind }> {
  let start = 1;
  let kind: Kind = lines[0]?.startsWith("- ") ? "entry" : "section";
  for (let i = 1; i < lines.length; i++) {
    const next = kindOf(lines[i] ?? "");
    if (next) {
      yield { start, end: i, kind };
      start = i + 1;
      kind = next;
    }
  }
  yield { start, end: lines.length, kind };
}

interface Chunk { text: string; startLine: number; endLine: number; entry: boolean }

/** chunkMarkdown: per entry (MEMORY.md and USER.md) or the whole file, at most tokens × 4 characters a chunk; then
 * prepareMemoryIndexChunks: blank chunks dropped, a section chunk of only headings and blank lines joined with the
 * chunk after it. */
export function chunkMarkdown(content: string, perEntry: boolean): string[] {
  const lines = content.split("\n");
  const maxChars = Math.max(32, CHUNKING.tokens * CHARS_PER_TOKEN);
  const overlapChars = Math.max(0, CHUNKING.overlap * CHARS_PER_TOKEN);
  const chunks: Chunk[] = [];
  const spans = perEntry ? [...entrySpans(lines)] : [{ start: 1, end: lines.length, kind: "section" as Kind }];
  for (const span of spans) {
    let current: { line: string; no: number }[] = [];
    let currentChars = 0;
    const flush = () => {
      if (current.length > 0) {
        chunks.push({ text: current.map((c) => c.line).join("\n"), startLine: current[0]!.no, endLine: current.at(-1)!.no, entry: span.kind === "entry" });
      }
    };
    const carry = (window: number) => {
      if (window <= 0 || current.length === 0) {
        current = [];
        currentChars = 0;
        return;
      }
      let acc = 0;
      const kept: { line: string; no: number }[] = [];
      for (let i = current.length - 1; i >= 0; i--) {
        const c = current[i]!;
        const size = est(c.line) + 1;
        if (size > window - acc) {
          if (kept.length === 0) {
            const tail = c.line.slice(Math.max(0, c.line.length - (window - acc - 1)));
            if (tail.length > 0) {
              kept.unshift({ line: tail, no: c.no });
              acc += est(tail) + 1;
            }
          }
          break;
        }
        acc += size;
        kept.unshift(c);
        if (acc >= window) break;
      }
      current = kept;
      currentChars = acc;
    };
    const segment = (s: string, no: number, chars: number) => {
      const size = chars + 1;
      if (currentChars + size > maxChars && current.length > 0) {
        flush();
        carry(Math.min(overlapChars, Math.max(0, maxChars - size)));
      }
      current.push({ line: s, no });
      currentChars += size;
    };
    for (let i = span.start - 1; i < span.end; i++) {
      const line = lines[i] ?? "";
      if (line.length === 0) segment("", i + 1, 0);
      for (let start = 0; start < line.length;) {
        const coarse = line.slice(start, start + maxChars);
        segment(coarse, i + 1, est(coarse));
        start += coarse.length;
      }
    }
    flush();
  }
  const out: Chunk[] = [];
  for (const chunk of chunks) {
    if (!chunk.text.trim()) continue;
    const prev = out.at(-1);
    if (prev && !prev.entry && chunk.endLine > prev.endLine && prev.text.split("\n").every((line, i) =>
      (!line.trim() || /^ {0,3}#{1,6}(?:\s|$)/u.test(line)) && !line.includes("<!--")
      && line.trimEnd() === (lines[prev.startLine + i - 1] ?? "").trimEnd())) {
      const following = chunk.text.split("\n").slice(Math.max(0, prev.endLine - chunk.startLine + 1));
      out.pop();
      out.push({ text: [prev.text, ...following].join("\n"), startLine: prev.startLine, endLine: chunk.endLine, entry: chunk.entry });
      continue;
    }
    out.push(chunk);
  }
  return out.map((c) => c.text);
}

/** The memory files of a workspace, in the order the index lists them, with their text. */
export function memoryFiles(workspace: string): { path: string; text: string }[] {
  const out: { path: string; text: string }[] = [];
  for (const name of ["MEMORY.md", "USER.md"]) {
    const p = join(workspace, name);
    if (existsSync(p)) out.push({ path: name, text: readFileSync(p, "utf8") });
  }
  const walk = (dir: string) => {
    if (!existsSync(dir)) return;
    for (const n of readdirSync(dir).sort()) {
      const p = join(dir, n);
      if (statSync(p).isDirectory()) walk(p);
      else if (n.endsWith(".md")) out.push({ path: relative(workspace, p), text: readFileSync(p, "utf8") });
    }
  };
  walk(join(workspace, "memory"));
  return out;
}

/** The start-up sync's request body: every chunk of every memory file, as one batch. */
export function embeddingsBody(model: string, files: { path: string; text: string }[]): string {
  const input = files.flatMap((f) => chunkMarkdown(f.text, f.path === "MEMORY.md" || f.path === "USER.md"));
  return JSON.stringify({ model, input });
}
