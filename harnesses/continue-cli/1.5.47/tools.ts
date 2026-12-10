// The Continue CLI 1.5.47 rebuild's tools and tool-side rules (host side).
// - The tools are stubs: replay feeds cn's recorded results; live answers with a fixed text (`--no-tools`) or an
//   error. cn's own tools (Read/Write/List/Edit with its read-before-edit set, Bash through `$SHELL -l -c` with tail
//   truncation divided by the reply's call count, Fetch, Checklist, background jobs, Skills, Search) are not ported
//   (NOTES.md gap 11).
// - `requiredReasons`: cn's check before a tool runs (tools/index.tsx validateToolCallArgsPresent): the first required
//   parameter that is missing or null, `Required parameter "<name>" missing for tool "<tool>"`. Types are not checked
//   by cn (a wrong type reaches the tool, whose own error the recording has: NOTES.md gap 7).
// - `blocked`: the verdict of @continuedev/terminal-security's evaluateTerminalCommandSecurity that matters in `--auto`
//   mode, "disabled" (sudo, su, chmod 777/775/+s, chown …root…, rm -rf with a system path, eval, exec, iptables, mkfs,
//   dd of=/dev/…, kernel modules, …): cn answers `Command blocked by security policy` without running the command,
//   and a headless run then ends after the reply's calls. Ported from packages/terminal-security at d3f60ba with a
//   simplified tokenizer in place of the `shell-quote` package (quotes, escapes, operators, comments, `$VAR` read as
//   "", globs kept as words); replay checks it against cn's recorded answers.
// Apache License 2.0: Continue (c) Continue Dev, Inc.; changes: ported to the runner.
type Obj = Record<string, any>;

export const BLOCKED = "Command blocked by security policy";
/** Tools after whose reply cn's run ends: Exit (process exit 1) and AskQuestion (nothing answers in headless mode). */
export const ENDING_TOOLS = new Set(["Exit", "AskQuestion"]);

/** cn's required-parameter check, or null when every required parameter is there. */
export function requiredReasons(tool: string, schema: Obj | undefined, args: unknown): string | null {
  for (const name of (schema?.required ?? []) as string[]) {
    if (args === null || args === undefined) return `Cannot read properties of ${args === null ? "null" : "undefined"} (reading '${name}')`;
    const v = (args as Obj)[name];
    if (v === undefined || v === null) return `Required parameter "${name}" missing for tool "${tool}"`;
  }
  return null;
}

// ---------- terminal security: the "disabled" verdict ----------

type Token = string | { op: string } | { comment: string };
const OPERATORS = ["||", "&&", ";;", "|&", "<(", ">>", ">&", "<&", "&", ";", "(", ")", "|", "<", ">"];

/** A tokenizer in the manner of shell-quote's parse without an environment. */
function tokenize(s: string): Token[] {
  const out: Token[] = [];
  let i = 0;
  let cur: string | null = null;
  const push = () => { if (cur !== null) out.push(cur); cur = null; };
  while (i < s.length) {
    const c = s[i]!;
    if (c === " " || c === "\t" || c === "\n") { push(); i++; continue; }
    const op = OPERATORS.find((o) => s.startsWith(o, i));
    if (op) { push(); out.push({ op }); i += op.length; continue; }
    if (c === "#" && cur === null) { out.push({ comment: s.slice(i + 1) }); break; }
    if (c === "'") {
      const j = s.indexOf("'", i + 1);
      cur = (cur ?? "") + s.slice(i + 1, j < 0 ? s.length : j);
      i = j < 0 ? s.length : j + 1;
      continue;
    }
    if (c === '"') {
      let j = i + 1;
      let v = "";
      while (j < s.length && s[j] !== '"') {
        if (s[j] === "\\" && j + 1 < s.length && '"\\$`'.includes(s[j + 1]!)) { v += s[j + 1]; j += 2; continue; }
        if (s[j] === "$") {
          const m = /^\$(\{[^}]*\}|[A-Za-z_][A-Za-z0-9_]*|[0-9@*#?$!-])/.exec(s.slice(j));
          if (m) { j += m[0].length; continue; }
        }
        v += s[j];
        j++;
      }
      cur = (cur ?? "") + v;
      i = j + 1;
      continue;
    }
    if (c === "\\" && i + 1 < s.length) { cur = (cur ?? "") + s[i + 1]; i += 2; continue; }
    if (c === "$") {
      const m = /^\$(\{[^}]*\}|[A-Za-z_][A-Za-z0-9_]*|[0-9@*#?$!-])/.exec(s.slice(i));
      if (m) { cur = cur ?? ""; i += m[0].length; continue; }
    }
    cur = (cur ?? "") + c;
    i++;
  }
  push();
  return out;
}

const DANGEROUS_PATHS = (a: string) => a === "/" || a === "/*" || a === "~" || a === "~/*" || a === "/usr" || a === "/etc"
  || a === "/bin" || a === "/sbin" || a.startsWith("/usr/") || a.startsWith("/etc/") || a.startsWith("/bin/") || a.startsWith("/sbin/");
const RM_CRITICAL = ["/etc/passwd", "/etc/shadow", "/etc/sudoers", "/etc/hosts", "/boot/", "/sys/", "/proc/", "/dev/", "/bin/",
  "/sbin/", "/usr/bin/", "/usr/sbin/", "/lib/", "/lib64/"];

/** isCriticalCommand: the commands evaluateTerminalCommandSecurity always disables. */
function critical(base: string, args: string[]): boolean {
  if (base.startsWith("mkfs")) return true;
  const all = [base, ...args];
  const rf = all.some((a) => a === "-rf" || a === "-fr" || (a.startsWith("-") && a.includes("r") && a.includes("f")))
    || (all.includes("-r") && all.includes("-f")) || (all.includes("--recursive") && all.includes("--force"));
  if (rf && all.some(DANGEROUS_PATHS)) return true;
  if (base === "rm" && args.some((a) => RM_CRITICAL.some((p) => a.includes(p)))) return true;
  if (base === "del" && ((args.includes("/s") && args.includes("/q")) || args.some((a) => a.toLowerCase().includes("c:\\") || a.includes("c:/")))) return true;
  if (base === "format" || base === "cipher") return true;
  if (base === "dd" && args.some((a) => a.includes("of=/dev/"))) return true;
  if (["sudo", "su", "doas", "runas", "gsudo", "psexec"].includes(base)) return true;
  if (base === "chmod" && args.some((a) => ["777", "776", "775", "+s", "u+s", "g+s"].includes(a))) return true;
  if (base === "chown" && args.some((a) => a.includes("root"))) return true;
  if (base === "icacls" && args.some((a) => a.toLowerCase().includes("everyone:f") || a.includes("*s-1-1-0:(oi)(ci)f"))) return true;
  if (base === "takeown") return true;
  if (["insmod", "modprobe", "rmmod", "iptables", "ip6tables", "nftables"].includes(base)) return true;
  return base === "eval" || base === "exec";
}

function disabledTokens(tokens: Token[]): boolean {
  let cur: string[] = [];
  const check = () => cur.length > 0 && critical(cur[0]!.toLowerCase(), cur.slice(1));
  for (const t of tokens) {
    if (typeof t === "string") cur.push(t);
    else if ("op" in t) { if (check()) return true; cur = []; }
  }
  return check();
}

function substitutions(command: string): string[] {
  const out: string[] = [];
  for (const m of command.match(/`([^`]+)`/g) ?? []) out.push(m.slice(1, -1));
  let idx = 0;
  while (idx < command.length) {
    const d = command.indexOf("$(", idx);
    if (d === -1) break;
    let depth = 1;
    let end = d + 2;
    while (end < command.length && depth > 0) {
      if (command[end] === "(") depth++;
      else if (command[end] === ")") depth--;
      end++;
    }
    if (depth === 0) {
      const inner = command.slice(d + 2, end - 1);
      out.push(inner);
      if (inner.includes("$(") || inner.includes("`")) out.push(...substitutions(inner));
    }
    idx = end;
  }
  return out;
}

/** Whether cn's policy disables this Bash command (it is then never run). */
export function blocked(command: unknown): boolean {
  if (typeof command !== "string" || command.trim() === "") return false;
  for (const line of command.trim().split(/\r?\n|\r/)) {
    const l = line.trim();
    if (l === "") continue;
    const tokens = tokenize(l);
    if (disabledTokens(tokens) || disabledTokens(tokens.filter((t) => t !== ""))) return true;
    if (/`|\$\(|<\(|>\(/.test(l) && substitutions(l).some((s) => blocked(s))) return true;
  }
  return false;
}

// ---------- live stubs ----------

/** A stub tool (live only; never run against a machine you care about). */
export function runTool(tool: string, args: Obj, noTools: boolean): { ok: boolean; result?: string; error?: string } {
  if (tool === "Bash" && blocked(args.command)) return { ok: false, error: BLOCKED };
  if (noTools) return { ok: true, result: "Tools are disabled in this smoke test." };
  return { ok: false, error: `Error executing tool ${tool}: the rebuild's tools are stubs` };
}
