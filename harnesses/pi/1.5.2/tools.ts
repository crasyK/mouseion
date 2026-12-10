// pi 1.5.2's four default tools, rebuilt for the bare runner. Texts and limits follow pi's
// packages/coding-agent/src/core/tools/{truncate,bash,read,edit,write}.ts (MIT, (c) 2025 Mario Zechner).
// Every answer is plain text, errors included: pi's isError flag never reaches the model on Chat Completions.
// Not rebuilt: image reads (answered with the text-only note), edit's fuzzy fallback, and bash's live streaming.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { access, constants, mkdir, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, isAbsolute, join, resolve } from "node:path";

export const MAX_LINES = 2000;
export const MAX_BYTES = 50 * 1024;

const bytes = (s: string) => Buffer.byteLength(s, "utf-8");

export function formatSize(n: number): string {
  if (n < 1024) return `${n}B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)}KB`;
  return `${(n / (1024 * 1024)).toFixed(1)}MB`;
}

function countLines(content: string): string[] {
  if (content.length === 0) return [];
  const lines = content.split("\n");
  if (content.endsWith("\n")) lines.pop();
  return lines;
}

interface Truncation {
  content: string; truncated: boolean; truncatedBy: "lines" | "bytes" | null; totalLines: number;
  outputLines: number; outputBytes: number; lastLinePartial: boolean; firstLineExceedsLimit: boolean;
}

export function truncateHead(content: string): Truncation {
  const lines = countLines(content);
  const base = { totalLines: lines.length, lastLinePartial: false, firstLineExceedsLimit: false };
  if (lines.length <= MAX_LINES && bytes(content) <= MAX_BYTES) {
    return { ...base, content, truncated: false, truncatedBy: null, outputLines: lines.length, outputBytes: bytes(content) };
  }
  if (bytes(lines[0]!) > MAX_BYTES) {
    return { ...base, content: "", truncated: true, truncatedBy: "bytes", outputLines: 0, outputBytes: 0, firstLineExceedsLimit: true };
  }
  const out: string[] = [];
  let used = 0;
  let by: "lines" | "bytes" = "lines";
  for (let i = 0; i < lines.length && i < MAX_LINES; i++) {
    const size = bytes(lines[i]!) + (i > 0 ? 1 : 0);
    if (used + size > MAX_BYTES) {
      by = "bytes";
      break;
    }
    out.push(lines[i]!);
    used += size;
  }
  if (out.length >= MAX_LINES && used <= MAX_BYTES) by = "lines";
  const text = out.join("\n");
  return { ...base, content: text, truncated: true, truncatedBy: by, outputLines: out.length, outputBytes: bytes(text) };
}

function tailBytes(line: string, max: number): string {
  const buf = Buffer.from(line, "utf-8");
  if (buf.length <= max) return line;
  let start = buf.length - max;
  while (start < buf.length && (buf[start]! & 0xc0) === 0x80) start++; // don't start inside a character
  return buf.subarray(start).toString("utf-8");
}

export function truncateTail(content: string): Truncation {
  const lines = countLines(content);
  const base = { totalLines: lines.length, firstLineExceedsLimit: false };
  if (lines.length <= MAX_LINES && bytes(content) <= MAX_BYTES) {
    return { ...base, content, truncated: false, truncatedBy: null, outputLines: lines.length, outputBytes: bytes(content), lastLinePartial: false };
  }
  const out: string[] = [];
  let used = 0;
  let by: "lines" | "bytes" = "lines";
  let partial = false;
  for (let i = lines.length - 1; i >= 0 && out.length < MAX_LINES; i--) {
    const size = bytes(lines[i]!) + (out.length > 0 ? 1 : 0);
    if (used + size > MAX_BYTES) {
      by = "bytes";
      if (out.length === 0) {
        const cut = tailBytes(lines[i]!, MAX_BYTES);
        out.unshift(cut);
        used = bytes(cut);
        partial = true;
      }
      break;
    }
    out.unshift(lines[i]!);
    used += size;
  }
  if (out.length >= MAX_LINES && used <= MAX_BYTES) by = "lines";
  const text = out.join("\n");
  return { ...base, content: text, truncated: true, truncatedBy: by, outputLines: out.length, outputBytes: bytes(text), lastLinePartial: partial };
}

export interface ToolEnv { cwd: string; env: Record<string, string> }

const resolvePath = (cwd: string, p: string) => {
  const home = process.env.HOME ?? "/";
  const expanded = p === "~" ? home : p.startsWith("~/") ? join(home, p.slice(2)) : p;
  return isAbsolute(expanded) ? expanded : resolve(cwd, expanded);
};
const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

export async function bash(args: { command: string; timeout?: number }, t: ToolEnv): Promise<string> {
  const chunks: Buffer[] = [];
  const started = Date.now();
  let shellExit: { exitCode: number; afterSeconds: number } | undefined;
  const result = await new Promise<{ code: number | null; timedOut: boolean }>((done) => {
    const child = spawn("bash", ["-c", args.command], { cwd: t.cwd, env: { ...process.env, ...t.env }, detached: true });
    child.stdout.on("data", (d: Buffer) => chunks.push(d));
    child.stderr.on("data", (d: Buffer) => chunks.push(d));
    let timedOut = false;
    const timer = args.timeout && args.timeout > 0
      ? setTimeout(() => {
        timedOut = true;
        try { process.kill(-child.pid!, "SIGKILL"); } catch { /* already gone */ }
      }, args.timeout * 1000)
      : undefined;
    child.on("exit", (code) => {
      // the shell itself is done; background processes may still hold the pipes open
      shellExit = { exitCode: code ?? 128, afterSeconds: Math.round((Date.now() - started) / 100) / 10 };
    });
    child.on("close", (code, signal) => {
      if (timer) clearTimeout(timer);
      const fromSignal = signal ? 128 + (({ SIGHUP: 1, SIGINT: 2, SIGKILL: 9, SIGTERM: 15 } as Record<string, number>)[signal] ?? 0) : null;
      done({ code: code ?? fromSignal, timedOut });
    });
  });
  const full = new TextDecoder("utf-8").decode(Buffer.concat(chunks));
  const tr = truncateTail(full);
  const format = (empty: string) => {
    let text = tr.content || empty;
    if (tr.truncated) {
      const path = join(tmpdir(), `pi-bash-${randomBytes(8).toString("hex")}.log`);
      void writeFile(path, full);
      const start = tr.totalLines - tr.outputLines + 1;
      const end = tr.totalLines;
      if (tr.lastLinePartial) text += `\n\n[Showing last ${formatSize(tr.outputBytes)} of line ${end} (line is ${formatSize(bytes(countLines(full).at(-1) ?? ""))}). Full output: ${path}]`;
      else if (tr.truncatedBy === "lines") text += `\n\n[Showing lines ${start}-${end} of ${tr.totalLines}. Full output: ${path}]`;
      else text += `\n\n[Showing lines ${start}-${end} of ${tr.totalLines} (${formatSize(MAX_BYTES)} limit). Full output: ${path}]`;
    }
    return text;
  };
  const status = (text: string, s: string) => `${text ? `${text}\n\n` : ""}${s}`;
  if (result.timedOut) {
    let s = `Command timed out after ${args.timeout} seconds`;
    if (shellExit && shellExit.afterSeconds < (args.timeout ?? 0)) {
      s += `. The shell exited with code ${shellExit.exitCode} after ${shellExit.afterSeconds} seconds, but background processes it started kept writing output until the timeout.`;
    }
    return status(format(""), s);
  }
  if (result.code === null) return status(format("(no output)"), "Command terminated without an exit code");
  if (result.code !== 0) return status(format("(no output)"), `Command exited with code ${result.code}`);
  return format("(no output)");
}

const IMAGE_MAGIC: [string, number[]][] = [
  ["image/png", [0x89, 0x50, 0x4e, 0x47]], ["image/jpeg", [0xff, 0xd8, 0xff]], ["image/gif", [0x47, 0x49, 0x46, 0x38]],
  ["image/bmp", [0x42, 0x4d]],
];

export async function read(args: { path: string; offset?: number; limit?: number }, t: ToolEnv): Promise<string> {
  const abs = resolvePath(t.cwd, args.path);
  try {
    await access(abs, constants.R_OK);
    const raw = await readFile(abs);
    const mime = IMAGE_MAGIC.find(([, m]) => m.every((b, i) => raw[i] === b))?.[0]
      ?? (raw.subarray(0, 4).toString() === "RIFF" && raw.subarray(8, 12).toString() === "WEBP" ? "image/webp" : undefined);
    // pi keeps the image in the result; for a text-only model its wire text ends in a placeholder for it, which
    // compaction.ts reads back as an image (4800 chars in pi's estimates). The image itself isn't rebuilt.
    if (mime) return `Read image file [${mime}]\n[Current model does not support images. The image will be omitted from this request.]\n(tool image omitted: model does not support images)`;
    const content = raw.toString("utf-8");
    const all = content.split("\n");
    const start = args.offset ? Math.max(0, args.offset - 1) : 0;
    if (start >= all.length) return `Offset ${args.offset} is beyond end of file (${all.length} lines total)`;
    const selected = args.limit !== undefined ? all.slice(start, start + args.limit) : all.slice(start);
    const tr = truncateHead(selected.join("\n"));
    if (tr.firstLineExceedsLimit) {
      const n = start + 1;
      return `[Line ${n} is ${formatSize(bytes(all[start]!))}, exceeds ${formatSize(MAX_BYTES)} limit. Use bash: sed -n '${n}p' ${args.path} | head -c ${MAX_BYTES}]`;
    }
    if (tr.truncated) {
      const s = start + 1;
      const e = start + tr.outputLines;
      const note = tr.truncatedBy === "lines"
        ? `[Showing lines ${s}-${e} of ${all.length}. Use offset=${e + 1} to continue.]`
        : `[Showing lines ${s}-${e} of ${all.length} (${formatSize(MAX_BYTES)} limit). Use offset=${e + 1} to continue.]`;
      return `${tr.content}\n\n${note}`;
    }
    if (args.limit !== undefined && start + args.limit < all.length) {
      const remaining = all.length - (start + args.limit);
      return `${tr.content}\n\n[${remaining} more lines in file. Use offset=${start + args.limit + 1} to continue.]`;
    }
    return tr.content;
  } catch (e) {
    return message(e);
  }
}

export async function write(args: { path: string; content: string }, t: ToolEnv): Promise<string> {
  const abs = resolvePath(t.cwd, args.path);
  try {
    await mkdir(dirname(abs), { recursive: true });
    await writeFile(abs, args.content, "utf-8");
    return `Successfully wrote to ${args.path}`;
  } catch (e) {
    return message(e);
  }
}

export async function edit(args: { path: string; edits: { oldText: string; newText: string }[] }, t: ToolEnv): Promise<string> {
  const p = args.path;
  if (!Array.isArray(args.edits) || args.edits.length === 0) return "Edit tool input is invalid. edits must contain at least one replacement.";
  const abs = resolvePath(t.cwd, p);
  let raw: string;
  try {
    raw = await readFile(abs, "utf-8");
  } catch (e) {
    const code = (e as NodeJS.ErrnoException).code ?? "UNKNOWN";
    return `Could not edit file: ${p}. Error code: ${code}.`;
  }
  const bom = raw.startsWith("﻿") ? "﻿" : "";
  const body = bom ? raw.slice(1) : raw;
  const crlf = body.includes("\r\n");
  const text = body.replaceAll("\r\n", "\n");
  const many = args.edits.length > 1;
  const spans: { start: number; end: number; newText: string; i: number }[] = [];
  for (const [i, e] of args.edits.entries()) {
    const oldText = e.oldText.replaceAll("\r\n", "\n");
    if (oldText.length === 0) return many ? `edits[${i}].oldText must not be empty in ${p}.` : `oldText must not be empty in ${p}.`;
    const first = text.indexOf(oldText);
    if (first < 0) {
      return many
        ? `Could not find edits[${i}] in ${p}. The oldText must match exactly including all whitespace and newlines.`
        : `Could not find the exact text in ${p}. The old text must match exactly including all whitespace and newlines.`;
    }
    let count = 0;
    for (let at = text.indexOf(oldText); at >= 0; at = text.indexOf(oldText, at + 1)) count++;
    if (count > 1) {
      return many
        ? `Found ${count} occurrences of edits[${i}] in ${p}. Each oldText must be unique. Please provide more context to make it unique.`
        : `Found ${count} occurrences of the text in ${p}. The text must be unique. Please provide more context to make it unique.`;
    }
    spans.push({ start: first, end: first + oldText.length, newText: e.newText.replaceAll("\r\n", "\n"), i });
  }
  const sorted = [...spans].sort((a, b) => a.start - b.start);
  for (let k = 1; k < sorted.length; k++) {
    if (sorted[k]!.start < sorted[k - 1]!.end) {
      const [a, b] = [sorted[k - 1]!.i, sorted[k]!.i].sort((x, y) => x - y);
      return `edits[${a}] and edits[${b}] overlap in ${p}. Merge them into one edit or target disjoint regions.`;
    }
  }
  let out = text;
  for (const s of [...sorted].reverse()) out = out.slice(0, s.start) + s.newText + out.slice(s.end);
  if (out === text) {
    return many
      ? `No changes made to ${p}. The replacements produced identical content.`
      : `No changes made to ${p}. The replacement produced identical content. This might indicate an issue with special characters or the text not existing as expected.`;
  }
  try {
    await writeFile(abs, bom + (crlf ? out.replaceAll("\n", "\r\n") : out), "utf-8");
  } catch (e) {
    return `Could not edit file: ${p}. Error code: ${(e as NodeJS.ErrnoException).code ?? "UNKNOWN"}.`;
  }
  return `Successfully replaced ${spans.length} block(s) in ${p}.`;
}

export const TOOLS = { read, bash, edit, write } as const;
