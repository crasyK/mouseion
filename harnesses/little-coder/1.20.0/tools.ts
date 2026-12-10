// little-coder 1.20.0's behaviour in its Terminal-Bench setting, for the hooks and tools of harness.yaml: ports of
// the extensions that act there (.pi/extensions/*), of the Harbor adapter's shell proxy
// (benchmarks/harbor_adapter/little_coder_agent.py) and of the bits of pi 0.83's agent loop the hooks stand for.
// Apache License 2.0, (c) 2026 Itay Inbar (little-coder); pi (c) 2025 Mario Zechner, MIT.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

type Obj = Record<string, unknown>;

// ---------- the adapter's shell proxy (_HarborShellProxy, _format_output) ----------

const ANSI_RE = /\x1b\[[0-?]*[ -/]*[@-~]/g;
const MAX_LINES = 200;

/** _format_output: stdout, "\n[stderr]\n" + stderr, ANSI and \r removed, equal runs collapsed, head/tail, footer.
 * Python's str.split("\n") and len() count code points; lines are compared whole, so JS strings do the same. */
export function formatOutput(stdout: string, stderr: string, code: number, cwd: string, timedOut: boolean): string {
  const raw = (stdout || "") + (stderr ? `\n[stderr]\n${stderr}` : "");
  const cleaned = raw.replace(ANSI_RE, "").replaceAll("\r", "");
  let deduped: string[] = [];
  let last: string | null = null;
  let dup = 0;
  for (const ln of cleaned.split("\n")) {
    if (ln === last) {
      dup++;
      continue;
    }
    if (dup > 0) deduped.push(`  [... ${dup} duplicate line(s) collapsed ...]`);
    dup = 0;
    deduped.push(ln);
    last = ln;
  }
  if (dup > 0) deduped.push(`  [... ${dup} duplicate line(s) collapsed ...]`);
  let truncated = false;
  if (deduped.length > MAX_LINES) {
    const head = Math.floor(MAX_LINES / 2);
    const tail = Math.floor(MAX_LINES / 4);
    const skipped = deduped.length - head - tail;
    deduped = [...deduped.slice(0, head), `  [... ${skipped} lines truncated ...]`, ...deduped.slice(-tail)];
    truncated = true;
  }
  const body = deduped.join("\n");
  const bits = [`exit=${code}`, `cwd=${cwd}`, `timed_out=${timedOut ? "true" : "false"}`];
  if (truncated) bits.push("output_truncated=true");
  bits.push("backend=harbor-env");
  const footer = `[${bits.join(" ")}]`;
  return body ? `${body}\n${footer}` : footer;
}

/** Python's str.strip() / lstrip() whitespace (enough for a pwd line). */
const pyStrip = (s: string) => s.replace(/^[\s\x1c-\x1f\x85]+|[\s\x1c-\x1f\x85]+$/gu, "");

/** One Harbor environment.exec: what came back, or the exception (TimeoutError or any other). */
export type ExecResult = { stdout: string | null; stderr: string | null; return_code: number | null } | { error: "timeout" | string };
export type Exec = (command: string, timeoutSec: number) => Promise<ExecResult>;

/** The adapter's stateful proxy: cwd tracked from a trailing pwd behind a sentinel. */
export class ShellProxy {
  cwd = "/app";
  constructor(readonly exec: Exec, readonly sentinel: () => string) {}

  /** The command the adapter hands to environment.exec. */
  wrap(command: string, sentinel: string): string {
    return `cd ${this.cwd} 2>/dev/null; { ${command} ; } ; __rc=$? ; printf '\\n${sentinel}:%d:' $__rc ; pwd`;
  }

  /** _exec_async: the result text for one ShellSession command, the cwd updated. */
  async run(command: string, timeout: number): Promise<string> {
    const sentinel = this.sentinel();
    const r = await this.exec(this.wrap(command, sentinel), timeout);
    return this.finish(r, sentinel);
  }

  /** The text for an exec result (also used to check recorded world entries against the recording). */
  finish(r: ExecResult, sentinel: string): string {
    if ("error" in r) {
      return r.error === "timeout"
        ? formatOutput("", "command timed out", -1, this.cwd, true)
        : formatOutput("", `env.exec error: ${r.error}`, -1, this.cwd, false);
    }
    let out = r.stdout || "";
    const err = r.stderr || "";
    const marker = out.lastIndexOf(`${sentinel}:`);
    let code = r.return_code ?? 0;
    if (marker >= 0) {
      const tail = out.slice(marker + sentinel.length + 1);
      const i = tail.indexOf(":");
      const parts = i < 0 ? [tail] : [tail.slice(0, i), tail.slice(i + 1)];
      // Python int(): optional sign, digits, surrounding whitespace, underscores between digits
      const p0 = parts[0]!.trim();
      if (/^[+-]?\d+(_\d+)*$/.test(p0)) code = parseInt(p0.replaceAll("_", ""), 10);
      if (parts.length > 1) {
        const first = parts[1]!.replace(/^[\r\n]+/, "").split("\n")[0] ?? "";
        if (pyStrip(first)) this.cwd = pyStrip(first);
      }
      out = out.slice(0, marker).replace(/\s+$/u, "");
    }
    return formatOutput(out, err, code, this.cwd, false);
  }

  reset(): void {
    this.cwd = "/app";
  }
}

/** The shell-session extension's three tools over the proxy (TB mode). */
export async function shellTool(name: string, args: Obj, proxy: ShellProxy, sessionId: string): Promise<string> {
  if (name === "ShellSession") {
    const cmd = String(args.command ?? "").trim();
    if (!cmd) return "Error: command is required";
    const raw = typeof args.timeout === "number" ? args.timeout : 30;
    const timeout = Math.max(5, Math.min(raw, 600));
    // The extension hands {op, session_id, command, timeout} to the adapter, which runs int(timeout).
    return proxy.run(cmd, Math.trunc(timeout));
  }
  if (name === "ShellSessionCwd") return proxy.run("pwd", 5);
  if (name === "ShellSessionReset") {
    proxy.reset();
    return `Session '${sessionId}' unstuck and reinitialized.`;
  }
  throw new Error(`Tool ${name} not found`);
}

// ---------- write-guard (write-guard/index.ts, _shared/shell-write.ts) ----------

const CHAIN_OPERATORS = ["&&", "||", ";", "|", "\n"];

function scan(cmd: string, visit: (ch: string, index: number, quoted: boolean) => void): void {
  let quote: '"' | "'" | null = null;
  for (let i = 0; i < cmd.length; i++) {
    const ch = cmd[i]!;
    if (quote === null && ch === "\\") {
      i++;
      continue;
    }
    if (quote === "'" && ch === "\\") {
      visit(ch, i, true);
      continue;
    }
    if (quote === null && (ch === '"' || ch === "'")) {
      quote = ch;
      continue;
    }
    if (quote !== null && ch === quote) {
      quote = null;
      continue;
    }
    visit(ch, i, quote !== null);
  }
}

const HEREDOC_START = /<<-?[ \t]*(?:'([^']*)'|"([^"]*)"|([A-Za-z_][A-Za-z0-9_]*))/;

export function stripHeredocBodies(cmd: string): string {
  let out = cmd;
  let searchFrom = 0;
  for (let guard = 0; guard < 32; guard++) {
    const rest = out.slice(searchFrom);
    const m = HEREDOC_START.exec(rest);
    if (!m || m.index === undefined) break;
    const at = searchFrom + m.index;
    if (out[at + 2] === "<") {
      searchFrom = at + 3;
      continue;
    }
    const delim = m[1] ?? m[2] ?? m[3] ?? "";
    const bodyStart = out.indexOf("\n", at + m[0].length);
    if (bodyStart === -1 || !delim) {
      searchFrom = at + m[0].length;
      continue;
    }
    const lines = out.slice(bodyStart + 1).split("\n");
    let consumed = 0;
    let closed = false;
    for (const line of lines) {
      consumed += line.length + 1;
      if (line.trim() === delim) {
        closed = true;
        break;
      }
    }
    const bodyEnd = closed ? Math.min(bodyStart + consumed, out.length) : out.length;
    out = out.slice(0, at) + out.slice(bodyEnd);
    searchFrom = at;
  }
  return out;
}

function splitCommandChain(raw: string): string[] {
  const cmd = stripHeredocBodies(raw);
  const cuts: { at: number; len: number }[] = [];
  scan(cmd, (_ch, i, quoted) => {
    if (quoted) return;
    for (const op of CHAIN_OPERATORS) {
      if (cmd.startsWith(op, i)) {
        const last = cuts[cuts.length - 1];
        if (last && i < last.at + last.len) return;
        cuts.push({ at: i, len: op.length });
        return;
      }
    }
  });
  const segments: string[] = [];
  let start = 0;
  for (const cut of cuts) {
    segments.push(cmd.slice(start, cut.at));
    start = cut.at + cut.len;
  }
  segments.push(cmd.slice(start));
  return segments.map((s) => s.trim()).filter((s) => s.length > 0);
}

const NON_DESTRUCTIVE = new Set(["/dev/null", "/dev/stdout", "/dev/stderr", "/dev/stdin", "/dev/tty", "/dev/zero", "/dev/full", "/dev/random", "/dev/urandom"]);
const nonDestructive = (p: string) => NON_DESTRUCTIVE.has(p) || /^\/dev\/fd\/\d+$/.test(p);

type WriteKind = "redirect" | "append" | "tee" | "dd";

export function detectWriteTargets(raw: string): { path: string; kind: WriteKind }[] {
  const cmd = stripHeredocBodies(raw);
  const writes: { path: string; kind: WriteKind }[] = [];
  const redirects: { at: number; kind: WriteKind }[] = [];
  scan(cmd, (ch, i, quoted) => {
    if (quoted || ch !== ">") return;
    if (cmd[i - 1] === ">") return;
    const append = cmd[i + 1] === ">";
    redirects.push({ at: i + (append ? 2 : 1), kind: append ? "append" : "redirect" });
  });
  for (const { at, kind } of redirects) {
    const rest = cmd.slice(at);
    if (rest.trimStart().startsWith("(")) continue;
    if (rest.startsWith("&")) continue;
    const target = splitWords(rest)[0] ?? "";
    if (!target || target.startsWith("&")) continue;
    writes.push({ path: unquote(target), kind });
  }
  for (const segment of splitCommandChain(cmd)) {
    const words = splitWords(segment);
    if (words.length === 0) continue;
    if (words[0] === "tee") {
      for (const w of words.slice(1)) {
        if (w.startsWith("-")) continue;
        writes.push({ path: unquote(w), kind: "tee" });
      }
    }
    if (words[0] === "dd") {
      for (const w of words.slice(1)) if (w.startsWith("of=")) writes.push({ path: unquote(w.slice(3)), kind: "dd" });
    }
  }
  const seen = new Set<string>();
  return writes.filter((w) => {
    if (!w.path || seen.has(w.path) || nonDestructive(w.path)) return false;
    seen.add(w.path);
    return true;
  });
}

function unquote(word: string): string {
  if (word.length >= 2 && (word[0] === '"' || word[0] === "'") && word[word.length - 1] === word[0]) return word.slice(1, -1);
  return word.replace(/\\(.)/g, "$1");
}

const WORD_BREAKS = new Set([">", "<", ";", "&", "|", "(", ")"]);

function splitWords(s: string): string[] {
  const words: string[] = [];
  let cur = "";
  let quote: '"' | "'" | null = null;
  for (let i = 0; i < s.length; i++) {
    const ch = s[i]!;
    if (quote === null && ch === "\\") {
      cur += ch + (s[i + 1] ?? "");
      i++;
      continue;
    }
    if (quote === null && (ch === '"' || ch === "'")) {
      quote = ch;
      cur += ch;
      continue;
    }
    if (quote !== null && ch === quote) {
      quote = null;
      cur += ch;
      continue;
    }
    if (quote === null && /\s/.test(ch)) {
      if (cur) words.push(cur);
      cur = "";
      continue;
    }
    if (quote === null && WORD_BREAKS.has(ch)) {
      if (cur) words.push(cur);
      cur = "";
      continue;
    }
    cur += ch;
  }
  if (cur) words.push(cur);
  return words;
}

const RESERVED = new Set(["con", "prn", "aux", "nul", ...Array.from({ length: 9 }, (_, i) => `com${i + 1}`), ...Array.from({ length: 9 }, (_, i) => `lpt${i + 1}`)]);

/** Node's path.join for POSIX (normalised: ".", "..", repeated slashes). */
export function posixJoin(...parts: string[]): string {
  const joined = parts.filter((p) => p.length > 0).join("/");
  return posixNormalize(joined.length > 0 ? joined : ".");
}

function posixNormalize(p: string): string {
  const abs = p.startsWith("/");
  const trailing = p.endsWith("/");
  const out: string[] = [];
  for (const seg of p.split("/")) {
    if (seg === "" || seg === ".") continue;
    if (seg === "..") {
      if (out.length > 0 && out[out.length - 1] !== "..") out.pop();
      else if (!abs) out.push("..");
      continue;
    }
    out.push(seg);
  }
  let r = (abs ? "/" : "") + out.join("/");
  if (r === "") r = abs ? "/" : ".";
  if (trailing && r !== "/") r += "/";
  return r;
}

const basename = (p: string) => {
  const s = p.replace(/\/+$/, "");
  return s.slice(s.lastIndexOf("/") + 1);
};

/** normalizeWritePath: "/<one segment>" and relative paths under pi's cwd. */
export function normalizeWritePath(filePath: string, cwd: string): string {
  if (/^\/[^/]+$/.test(filePath)) return posixJoin(cwd, filePath.slice(1));
  if (!filePath.startsWith("/")) return posixJoin(cwd, filePath);
  return filePath;
}

/** The files where pi runs (the controller image's `find / -xdev -printf '%y\t%p\t%l\n'`, plus what docker diff
 * adds), for existsSync: the path walked component by component, symbolic links followed. */
export class FileTree {
  private readonly kinds = new Map<string, { type: string; link: string }>();
  constructor(listing: string) {
    for (const line of listing.split("\n")) {
      if (!line) continue;
      const [type, path, link] = line.split("\t");
      if (type && path) this.kinds.set(path === "/" ? "/" : path.replace(/\/+$/, ""), { type, link: link ?? "" });
    }
    this.kinds.set("/", { type: "d", link: "" });
  }

  /** docker diff lines: "A /path" or "C /path" (added, changed: they exist), "D /path" (deleted). */
  applyDiff(diff: string): void {
    for (const line of diff.split("\n")) {
      const m = /^([ACD]) (.+)$/.exec(line);
      if (!m) continue;
      if (m[1] === "D") this.kinds.delete(m[2]!);
      else if (!this.kinds.has(m[2]!)) this.kinds.set(m[2]!, { type: "f", link: "" });
    }
  }

  /** Node's existsSync (stat, following links) for an absolute path. */
  exists(path: string): boolean {
    return this.resolve(path, 0) !== null;
  }

  private resolve(path: string, depth: number): string | null {
    if (depth > 40) return null;
    if (!path.startsWith("/")) return null;
    let cur = "/";
    const segs = path.split("/").filter((s) => s !== "");
    for (let i = 0; i < segs.length; i++) {
      const seg = segs[i]!;
      const kind = this.kinds.get(cur);
      // a component must be a directory to go through it (a file followed by "/x" or ".." fails: ENOTDIR)
      if (!kind || kind.type !== "d") return null;
      if (seg === ".") continue;
      const next = seg === ".." ? (cur === "/" ? "/" : cur.slice(0, cur.lastIndexOf("/")) || "/") : cur === "/" ? `/${seg}` : `${cur}/${seg}`;
      const k = this.kinds.get(next);
      if (!k) return null;
      if (k.type === "l") {
        const target = k.link.startsWith("/") ? k.link : `${cur === "/" ? "" : cur}/${k.link}`;
        const resolved = this.resolve(target, depth + 1);
        if (resolved === null) return null;
        cur = resolved;
      } else cur = next;
    }
    if (path.endsWith("/") && this.kinds.get(cur)?.type !== "d") return null;
    return cur;
  }
}

function editRecipe(resolved: string): string {
  return `Write refused — ${resolved} already exists.\n`
    + `\n`
    + `Write is for creating NEW files only. To change an existing file, use Edit:\n`
    + `  {"name": "edit", "input": {"path": "${resolved}", `
    + `"edits": [{"oldText": "<exact text currently in the file>", `
    + `"newText": "<replacement text>"}]}}\n`
    + `\n`
    + `If you do not already know the file's current content, Read it first to get the `
    + `exact text for oldText (whitespace and indentation must match). Include enough `
    + `surrounding context (2-3 lines) to make oldText unique in the file.\n`
    + `\n`
    + `For multiple changes, pass multiple entries in edits[] — one per location. Do NOT `
    + `retry Write; it will be refused again.`;
}

function writeVerdict(resolved: string, truncates: boolean, files: FileTree): string | null {
  const base = basename(resolved).toLowerCase();
  const stem = base.includes(".") ? base.slice(0, base.indexOf(".")) : base;
  if (RESERVED.has(stem)) {
    return `Write refused — "${basename(resolved)}" is a reserved Windows device name `
      + `(CON, PRN, AUX, NUL, COM1-9, LPT1-9). Writing it creates an undeletable `
      + `junk file on Windows and is almost never intended.\n`
      + `\n`
      + `If you wanted to discard output, don't write a file at all. If you wanted a `
      + `real file, choose a normal name (e.g. "notes.txt", "output.log").`;
  }
  if (!truncates) return null;
  if (!files.exists(resolved)) return null;
  return editRecipe(resolved);
}

/** write-guard's shell half: the refusal text for a ShellSession command, or null. */
export function shellWriteRefusal(command: string, cwd: string, files: FileTree): string | null {
  for (const write of detectWriteTargets(command)) {
    const resolved = normalizeWritePath(write.path, cwd);
    const reason = writeVerdict(resolved, write.kind !== "append", files);
    if (!reason) continue;
    const op = write.kind === "append" ? ">>" : write.kind === "redirect" ? ">" : write.kind;
    return `${reason}\n\n(This applies to shell redirection too — writing the file with \`${op}\` is the same write, so it is refused for the same reason.)`;
  }
  return null;
}

// ---------- knowledge-inject and skill-inject ----------

function parseSkillFile(text: string): { fm: Record<string, unknown>; body: string } | null {
  const parts = text.split("---");
  if (parts.length < 3) return null;
  const fmText = parts[1]!.trim();
  const body = parts.slice(2).join("---").trim();
  const fm: Record<string, unknown> = {};
  for (const line of fmText.split("\n")) {
    const m = line.match(/^(\w[\w_-]*)\s*:\s*(.*)$/);
    if (!m) continue;
    const key = m[1]!.trim();
    const val = m[2]!.trim();
    if (val.startsWith("[") && val.endsWith("]")) {
      fm[key] = val.slice(1, -1).split(",").map((s) => s.trim().replace(/^["']|["']$/g, "")).filter((s) => s.length > 0);
    } else if (/^-?\d+$/.test(val)) fm[key] = parseInt(val, 10);
    else if (val === "true" || val === "false") fm[key] = val === "true";
    else fm[key] = val;
  }
  return { fm, body };
}

interface KnowledgeEntry { topic: string; body: string; tokenCost: number; keywords: string[]; requiresTools: string[] }

/** The entries of skills/knowledge then skills/protocols, files in readdirSync's (libuv's strcmp) order. */
export function loadKnowledge(skillsDir: string): Map<string, KnowledgeEntry> {
  const entries = new Map<string, KnowledgeEntry>();
  for (const pack of ["knowledge", "protocols"]) {
    const dir = join(skillsDir, pack);
    const files = readdirSync(dir).filter((f) => f.endsWith(".md")).sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
    for (const file of files) {
      const parsed = parseSkillFile(readFileSync(join(dir, file), "utf8"));
      if (!parsed) continue;
      const fm = parsed.fm;
      const topic = (typeof fm.topic === "string" ? fm.topic : "") || (typeof fm.name === "string" ? fm.name : "");
      if (!topic || !parsed.body) continue;
      let cost = typeof fm.token_cost === "number" ? fm.token_cost : 150;
      if (cost > 150) cost = 150;
      const keywords = Array.isArray(fm.keywords) ? (fm.keywords as string[]).map((k) => k.toLowerCase()) : [];
      const requiresTools = Array.isArray(fm.requires_tools) ? (fm.requires_tools as string[]) : [];
      entries.set(topic, { topic, body: parsed.body, tokenCost: cost, keywords, requiresTools });
    }
  }
  return entries;
}

function scoreEntry(userText: string, e: KnowledgeEntry): number {
  if (e.keywords.length === 0) return 0;
  const textLower = userText.toLowerCase();
  const words = new Set(textLower.split(/\s+/).filter(Boolean));
  let score = 0;
  for (const kw of e.keywords) {
    if (kw.includes(" ")) {
      if (textLower.includes(kw)) score += 2.0;
    } else if (words.has(kw)) score += 1.0;
  }
  return score;
}

/** knowledge-inject's block for the prompt (budget 200, the default profile's), or "". */
export function knowledgeBlock(entries: Map<string, KnowledgeEntry>, prompt: string, system: string, allowed: Set<string>, opt = { budget: 200, contextLimit: 32768 }): string {
  if (entries.size === 0 || opt.budget <= 0 || !prompt) return "";
  if (Math.ceil(system.length / 3.5) > opt.contextLimit * 0.4) return "";
  const scored: { score: number; entry: KnowledgeEntry }[] = [];
  for (const e of entries.values()) {
    if (!e.requiresTools.every((t) => allowed.has(t))) continue;
    const s = scoreEntry(prompt, e);
    if (s >= 2.0) scored.push({ score: s, entry: e });
  }
  if (scored.length === 0) return "";
  scored.sort((a, b) => b.score - a.score);
  const selected: KnowledgeEntry[] = [];
  let used = 0;
  for (const { entry } of scored) {
    if (used + entry.tokenCost > opt.budget) continue;
    selected.push(entry);
    used += entry.tokenCost;
  }
  if (selected.length === 0) return "";
  let out = "\n\n## Algorithm Reference\n";
  for (const e of selected) out += `\n### ${e.topic}\n${e.body}\n`;
  return out;
}

const RESEARCH_TRIGGERS = [
  /\bbrows(?:e|ing|er)\b/i, /\bonline\b/i, /\bresearch(?:ing)?\b/i, /\blook\s+up\b/i, /\blookup\b/i,
  /\bsearch\s+(?:the|for)\b/i, /\bweb\s*search\b/i, /\bwikipedia\b/i, /\bwebsite\b/i, /\bweb\s*page\b/i,
  /\bgoogle\b/i, /\bcite|citation\b/i, /\bfact[-\s]?check/i,
];

/** skill-inject's block for a first prompt: no tool card can be chosen (none of INTENT_MAP's tools is allowed, and
 * nothing has run yet), so only the research directive, without EvidenceAdd. */
export function skillBlock(prompt: string, allowed: Set<string>): string {
  if (!RESEARCH_TRIGGERS.some((re) => re.test(prompt))) return "";
  const canCite = allowed.has("EvidenceAdd");
  const lines = ["", "## Research-first directive", "This task involves online research. Before producing a final answer:",
    "1. Use BrowserNavigate / BrowserExtract (or websearch for first hops) to gather facts."];
  if (canCite) {
    lines.push("2. Save each citable fact via EvidenceAdd before relying on it.");
    lines.push("3. Only after evidence is in place should you consider any edit/write tool calls.");
    lines.push("Skipping the gather step (going straight to edit/write or guessing from memory) is wrong — restart with the browse step instead.");
  } else {
    lines.push("2. Quote the exact span you rely on and name its source URL inline in your report.");
    lines.push("3. Only after the facts are gathered should you state a conclusion.");
    lines.push("Skipping the gather step (guessing from memory) is wrong — restart with the browse step instead.");
  }
  lines.push("");
  return lines.join("\n");
}

// ---------- quality-monitor (quality.ts) ----------

const STATE_CHANGING = new Set(["edit", "write", "multiedit", "notebookedit", "bash", "shellsession"]);

export interface ToolCallLike { name: string; input: unknown }

/** assessResponse with knownTools as quality-monitor collects them (every tool that started, so never unknown). */
export function assess(text: string, calls: ToolCallLike[], previous: ToolCallLike[]): string | null {
  if (!text.trim() && calls.length === 0) return "empty_response";
  for (const tc of calls) if (!tc.name) return "empty_tool_name";
  if (calls.length > 0 && previous.length > 0) {
    for (const tc of calls) {
      const input = JSON.stringify(tc.input);
      for (const prev of previous) {
        if (tc.name === prev.name && JSON.stringify(prev.input) === input) {
          const envChanged = previous.some((r) => !(r.name === tc.name && JSON.stringify(r.input) === input) && STATE_CHANGING.has(r.name.toLowerCase()));
          if (envChanged) continue;
          return "repeated_tool_call";
        }
      }
    }
  }
  for (const tc of calls) {
    if (tc.input && typeof tc.input === "object" && "_raw" in (tc.input as Obj)) return `malformed_args:${tc.name || "?"}`;
  }
  return null;
}

export function correction(reason: string): string {
  const fixed: Record<string, string> = {
    empty_response: "Your previous response was empty. Please respond with either text or a tool call to make progress on the task.",
    empty_tool_name: "Your tool call had an empty name. Please specify a valid tool name. Available tools include: Read, Write, Edit, Bash, Glob, Grep.",
    repeated_tool_call: "You just made the exact same tool call as your previous turn. This suggests you may be stuck in a loop. Please try a different approach or explain what you're trying to accomplish.",
  };
  if (reason.startsWith("malformed_args:")) {
    return `The arguments for tool '${reason.slice("malformed_args:".length)}' were malformed (not valid JSON). Please provide the arguments as a proper JSON object.`;
  }
  return fixed[reason] ?? `Issue detected: ${reason}. Please try again.`;
}

// ---------- output-parser (parser.ts) ----------

function escapeNewlinesInJsonStrings(text: string): string {
  const out: string[] = [];
  let inString = false;
  let i = 0;
  while (i < text.length) {
    const ch = text[i]!;
    if (ch === "\\" && inString && i + 1 < text.length) {
      out.push(ch, text[i + 1]!);
      i += 2;
      continue;
    }
    if (ch === '"') {
      inString = !inString;
      out.push(ch);
    } else if (inString && ch === "\n") out.push("\\n");
    else if (inString && ch === "\t") out.push("\\t");
    else if (inString && ch === "\r") out.push("\\r");
    else out.push(ch);
    i++;
  }
  return out.join("");
}

function balancedObjects(s: string): string[] {
  const out: string[] = [];
  let i = 0;
  while (i < s.length) {
    const start = s.indexOf("{", i);
    if (start < 0) break;
    let depth = 0;
    let quote: string | null = null;
    let esc = false;
    let closed = -1;
    for (let j = start; j < s.length; j++) {
      const c = s[j]!;
      if (quote) {
        if (esc) esc = false;
        else if (c === "\\") esc = true;
        else if (c === quote) quote = null;
        continue;
      }
      if (c === "'" || c === '"') quote = c;
      else if (c === "{") depth++;
      else if (c === "}" && --depth === 0) {
        closed = j;
        break;
      }
    }
    if (closed < 0) break;
    out.push(s.slice(start, closed + 1));
    i = closed + 1;
  }
  return out;
}

function toolCallInput(data: Obj): Obj {
  const raw = data.input ?? data.parameters ?? data.arguments ?? data.args;
  if (typeof raw === "string") {
    try {
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? (parsed as Obj) : {};
    } catch {
      return {};
    }
  }
  return raw && typeof raw === "object" && !Array.isArray(raw) ? (raw as Obj) : {};
}

function repairJson(raw: string): Obj {
  const trimmed = raw.trim();
  if (!trimmed) return {};
  try {
    return JSON.parse(trimmed);
  } catch { /* next */ }
  let fixed = escapeNewlinesInJsonStrings(trimmed);
  try {
    return JSON.parse(fixed);
  } catch { /* next */ }
  fixed = fixed.replace(/,\s*}/g, "}").replace(/,\s*]/g, "]");
  if (!fixed.includes('"') && fixed.includes("'")) fixed = fixed.replace(/'/g, '"');
  if (!fixed.includes('": ') && !fixed.includes('":"')) fixed = fixed.replace(/(?<=[{,\s])(\w+)\s*:/g, '"$1":');
  const openB = (fixed.match(/\{/g) || []).length - (fixed.match(/\}/g) || []).length;
  if (openB > 0) fixed += "}".repeat(openB);
  const openS = (fixed.match(/\[/g) || []).length - (fixed.match(/\]/g) || []).length;
  if (openS > 0) fixed += "]".repeat(openS);
  try {
    return JSON.parse(fixed);
  } catch { /* next */ }
  const obj = balancedObjects(fixed)[0];
  if (obj) {
    try {
      return JSON.parse(obj);
    } catch { /* next */ }
  }
  return { _raw: raw };
}

export interface TextCall { name: string; input: Obj; format: "fenced" | "tag" | "bare" | "liquid" }

const LIQUID_START = "<|tool_call_start|>";
const LIQUID_END = "<|tool_call_end|>";

function splitTopLevel(s: string, sep: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let quote: string | null = null;
  let esc = false;
  let cur = "";
  for (const c of s) {
    cur += c;
    if (quote) {
      if (esc) esc = false;
      else if (c === "\\") esc = true;
      else if (c === quote) quote = null;
      continue;
    }
    if (c === "'" || c === '"') quote = c;
    else if (c === "(" || c === "[" || c === "{") depth++;
    else if (c === ")" || c === "]" || c === "}") depth--;
    else if (c === sep && depth === 0) {
      parts.push(cur.slice(0, -1));
      cur = "";
    }
  }
  parts.push(cur);
  return parts;
}

function topLevelIndexOf(s: string, ch: string): number {
  let depth = 0;
  let quote: string | null = null;
  let esc = false;
  for (let i = 0; i < s.length; i++) {
    const c = s[i]!;
    if (quote) {
      if (esc) esc = false;
      else if (c === "\\") esc = true;
      else if (c === quote) quote = null;
      continue;
    }
    if (c === "'" || c === '"') quote = c;
    else if (c === "(" || c === "[" || c === "{") depth++;
    else if (c === ")" || c === "]" || c === "}") depth--;
    else if (c === ch && depth === 0) return i;
  }
  return -1;
}

const unescapePy = (s: string) => s.replace(/\\(['"\\nrt])/g, (_, c: string) => (c === "n" ? "\n" : c === "t" ? "\t" : c === "r" ? "\r" : c));

function parsePyValue(raw: string): unknown {
  const s = raw.trim();
  if (!s) return undefined;
  const c0 = s[0]!;
  if (c0 === "'" || c0 === '"') return unescapePy(s[s.length - 1] === c0 && s.length >= 2 ? s.slice(1, -1) : s.slice(1));
  if (c0 === "{") {
    const obj = repairJson(s);
    return "_raw" in obj && Object.keys(obj).length === 1 ? s : obj;
  }
  if (c0 === "[") {
    const inner = s.replace(/^\[/, "").replace(/\]$/, "");
    if (!inner.trim()) return [];
    return splitTopLevel(inner, ",").map(parsePyValue).filter((v) => v !== undefined);
  }
  if (s === "True" || s.toLowerCase() === "true") return true;
  if (s === "False" || s.toLowerCase() === "false") return false;
  if (s === "None" || s.toLowerCase() === "null" || s.toLowerCase() === "none") return null;
  if (/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(s)) return Number(s);
  return s;
}

function parsePyCall(raw: string): { name: string; input: Obj } | null {
  const s = raw.trim();
  const open = s.indexOf("(");
  if (open < 0) return null;
  const name = s.slice(0, open).trim();
  if (!/^[A-Za-z_]\w*$/.test(name)) return null;
  let depth = 0;
  let quote: string | null = null;
  let esc = false;
  let end = -1;
  for (let i = open; i < s.length; i++) {
    const c = s[i]!;
    if (quote) {
      if (esc) esc = false;
      else if (c === "\\") esc = true;
      else if (c === quote) quote = null;
      continue;
    }
    if (c === "'" || c === '"') quote = c;
    else if (c === "(") depth++;
    else if (c === ")") {
      depth--;
      if (depth === 0) {
        end = i;
        break;
      }
    }
  }
  const argsBlob = end >= 0 ? s.slice(open + 1, end) : s.slice(open + 1);
  const input: Obj = {};
  for (const part of splitTopLevel(argsBlob, ",")) {
    const seg = part.trim();
    if (!seg) continue;
    const eq = topLevelIndexOf(seg, "=");
    if (eq < 0) continue;
    const key = seg.slice(0, eq).trim();
    if (!/^[A-Za-z_]\w*$/.test(key)) continue;
    const val = parsePyValue(seg.slice(eq + 1));
    if (val !== undefined) input[key] = val;
  }
  return { name, input };
}

function parseLiquid(text: string): TextCall[] {
  const hasStart = text.includes(LIQUID_START);
  const hasEnd = text.includes(LIQUID_END);
  let region: string;
  if (hasStart || hasEnd) {
    let s = text;
    if (hasStart) s = s.slice(s.indexOf(LIQUID_START) + LIQUID_START.length);
    if (s.includes(LIQUID_END)) s = s.slice(0, s.indexOf(LIQUID_END));
    region = s;
  } else {
    const t = text.trim().replace(/^<think>[\s\S]*?<\/think>\s*/, "").trim();
    if (!(t.startsWith("[") && t.endsWith("]"))) return [];
    region = t;
  }
  region = region.replace(/<\|tool_call_(?:start|end)\|>/g, "").replace(/<\|im_end\|>/g, "").trim();
  if (region.startsWith("[")) region = region.slice(1);
  if (region.endsWith("]")) region = region.slice(0, -1);
  region = region.trim();
  if (!region) return [];
  const calls: TextCall[] = [];
  for (const part of splitTopLevel(region, ",")) {
    const call = parsePyCall(part);
    if (call) calls.push({ name: call.name, input: call.input, format: "liquid" });
  }
  return calls;
}

/** parseTextToolCalls. pi 0.83's extension context has no getAllTools, so output-parser filters nothing. */
export function parseTextToolCalls(text: string): TextCall[] {
  const calls: TextCall[] = [...parseLiquid(text)];
  let m: RegExpExecArray | null;
  const fenceRe = /```(?:tool|json)\s*\n([\s\S]*?)\n```/g;
  while ((m = fenceRe.exec(text))) {
    const data = repairJson(m[1]!);
    if (typeof data.name === "string" && data.name) calls.push({ name: data.name, input: toolCallInput(data), format: "fenced" });
  }
  const tagRe = /<tool_call>\s*([\s\S]*?)\s*<\/tool_call>/g;
  while ((m = tagRe.exec(text))) {
    const data = repairJson(m[1]!);
    if (typeof data.name === "string" && data.name) calls.push({ name: data.name, input: toolCallInput(data), format: "tag" });
  }
  if (calls.length === 0) {
    for (const chunk of balancedObjects(text)) {
      if (!/"name"\s*:\s*"/.test(chunk)) continue;
      const data = repairJson(chunk);
      const nested = /[{[]/.test(chunk.slice(1, -1));
      const hasArgs = data.input !== undefined || data.parameters !== undefined || data.arguments !== undefined || data.args !== undefined;
      if (nested && !hasArgs) continue;
      if (typeof data.name === "string" && data.name) calls.push({ name: data.name, input: toolCallInput(data), format: "bare" });
    }
  }
  return calls;
}

/** output-parser's follow-up for a reply without native calls, or null. */
export function parserFollowUp(text: string): string | null {
  if (!text) return null;
  const other = parseTextToolCalls(text).filter((c) => c.format !== "liquid");
  if (other.length === 0) return null;
  return "Your previous response embedded tool calls inside text (e.g. fenced ```tool blocks, <tool_call> tags, or bare JSON). "
    + "Please re-issue them as NATIVE tool calls. If the intended calls were: "
    + other.map((c) => `${c.name}(${JSON.stringify(c.input)})`).join("; ")
    + " — please execute them now using your tool-call channel, not text.";
}

// ---------- the texts of the loop ----------

export const THINKING_FOLLOW_UP = "[thinking budget exceeded] Please commit to an implementation now. Stop deliberating and use your tools to make progress.";
export const FINALIZE_FOLLOW_UP = "You have 5 turns left. Produce your final reply now, ending with a single line: `Answer: <value>`. "
  + "Do not start new tool chains; if you need a fact you don't have, answer with your best supported guess from EvidenceList rather than leaving it blank.";
export const truncatedCallText = (name: string) => `Tool call "${name}" was not executed: the response hit the output token limit, so its arguments may be truncated. Re-issue the tool call with complete arguments.`;

/** thinking-budget: chars/3.5 over the budget (4,096, the default profile's: GLM matches no model profile). */
export const THINKING_BUDGET = 4096;
export const overThinkingBudget = (chars: number) => Math.ceil(chars / 3.5) > THINKING_BUDGET;
