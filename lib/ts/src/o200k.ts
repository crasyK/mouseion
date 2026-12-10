// o200k_base token counts (tiktoken's BPE: the pre-tokenizer pattern, then byte-pair merges by rank), for the entries
// whose original counts with o200k_base (decision 26 (4): Continue CLI and MiniMax Code count with gpt-tokenizer's
// o200k_base). The twin of lib/rs `o200k` and lib/py `o200k`. The vocabulary is OpenAI's public `o200k_base.tiktoken`
// (MIT; sha256 446a9538…1a2d) in `lib/data/`, not in git (how to get it: lib/README.md).
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export const VOCAB = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "data", "o200k_base.tiktoken");

/** How the text is split before the merges: tiktoken's o200k_base pattern (Copilot CLI's Rust runtime); the npm
 * package gpt-tokenizer's o200k_base as Continue CLI 1.5.47 bundles it, which splits with its cl100k-style pattern
 * (flags `giu`) and refuses the special tokens by default (`count` throws, as its `encode` does); or gpt-tokenizer
 * 3.4.0's o200k_base as MiniMax Code 0.7.10 calls it (`countTokens(text, {allowedSpecial: "all"})`): tiktoken's
 * pattern with JavaScript's `\s` and no "ſ" folding, each special token one token. */
export type Split = "tiktoken" | "gpt-tokenizer" | "gpt-tokenizer-3";

// tiktoken's pattern: `(?i:'s|…)` spelt out (JavaScript's inline modifiers are newer than Node 22; "ſ" folds to
// "s"), `\s` as Unicode White_Space (Rust's), not JavaScript's
const W = "\\t-\\r \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const CONTR = "(?:'[sSſ]|'[tT]|'[rR][eE]|'[vV][eE]|'[mM]|'[lL][lL]|'[dD])?";
const PATTERNS: Record<Split, RegExp> = {
  tiktoken: new RegExp(
    [
      `[^\\r\\n\\p{L}\\p{N}]?[\\p{Lu}\\p{Lt}\\p{Lm}\\p{Lo}\\p{M}]*[\\p{Ll}\\p{Lm}\\p{Lo}\\p{M}]+${CONTR}`,
      `[^\\r\\n\\p{L}\\p{N}]?[\\p{Lu}\\p{Lt}\\p{Lm}\\p{Lo}\\p{M}]+[\\p{Ll}\\p{Lm}\\p{Lo}\\p{M}]*${CONTR}`,
      `\\p{N}{1,3}`,
      ` ?[^${W}\\p{L}\\p{N}]+[\\r\\n/]*`,
      `[${W}]*[\\r\\n]+`,
      `[${W}]+(?![^${W}])`,
      `[${W}]+`,
    ].join("|"),
    "gu",
  ),
  // gpt-tokenizer's CL_AND_O_TOKEN_SPLIT_PATTERN, as it is
  "gpt-tokenizer": /(?:'s|'t|'re|'ve|'m|'ll|'d)|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}{1,3}| ?[^\s\p{L}\p{N}]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+/giu,
  // gpt-tokenizer 3.4.0's O200K_TOKEN_SPLIT_PATTERN, as it is
  "gpt-tokenizer-3": /[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?:'(?:[sS]|[dD]|[mM]|[tT]|[lL][lL]|[vV][eE]|[rR][eE]))?|[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?:'(?:[sS]|[dD]|[mM]|[tT]|[lL][lL]|[vV][eE]|[rR][eE]))?|\p{N}{1,3}| ?[^\s\p{L}\p{N}]+[\r\n/]*|\s*[\r\n]+|\s+(?!\S)|\s+/gu,
};
export const SPECIAL = ["<|endoftext|>", "<|fim_prefix|>", "<|fim_middle|>", "<|fim_suffix|>", "<|im_start|>", "<|im_end|>", "<|im_sep|>", "<|endofprompt|>"];

const BIG = 2 ** 32;
const BOM = "\xef\xbb\xbf";
const isUtf8 = (latin1: string): boolean => {
  try {
    new TextDecoder("utf8", { fatal: true }).decode(Buffer.from(latin1, "latin1"));
    return true;
  } catch {
    return false;
  }
};

const rankCache = new Map<string, Map<string, number> | null>();

function readRanks(path: string): Map<string, number> | null {
  if (rankCache.has(path)) return rankCache.get(path)!;
  let ranks: Map<string, number> | null = null;
  try {
    const text = readFileSync(path, "utf8");
    ranks = new Map<string, number>();
    for (const line of text.split("\n")) {
      if (!line) continue;
      const sp = line.indexOf(" ");
      ranks.set(Buffer.from(line.slice(0, sp), "base64").toString("latin1"), Number(line.slice(sp + 1)));
    }
  } catch {
    ranks = null;
  }
  rankCache.set(path, ranks);
  return ranks;
}

export class Tokenizer {
  private constructor(private ranks: Map<string, number>, readonly split: Split) {}

  /** The vocabulary from `path` (lines `<base64 token> <rank>`), or null if it can't be read. Tokens are kept as
   * latin1 strings of their bytes. */
  static load(path: string = VOCAB, split: Split = "tiktoken"): Tokenizer | null {
    const ranks = readRanks(path);
    return ranks ? new Tokenizer(ranks, split) : null;
  }

  count(text: string): number {
    if (this.split === "gpt-tokenizer") for (const sp of SPECIAL) if (text.includes(sp)) throw new Error(`Disallowed special token found: ${sp}`);
    if (this.split !== "gpt-tokenizer-3") return this.plain(text);
    // allowedSpecial "all", as gpt-tokenizer 3.4.0's countNative finds them: its special-token pattern is sticky, so
    // a special token counts as one only where it starts the text or follows one directly, and then the text up to
    // twice that offset is counted first (`i.index + s`); anywhere else it is plain text
    let n = 0;
    let r = 0;
    for (;;) {
      const sp = SPECIAL.find((t) => text.startsWith(t, r));
      const o = sp === undefined ? undefined : 2 * r;
      n += this.plain(r === 0 && o === undefined ? text : text.slice(r, o ?? text.length));
      if (o === undefined) return n;
      n++;
      r = o + sp!.length;
    }
  }

  private plain(text: string): number {
    let n = 0;
    for (const m of text.matchAll(PATTERNS[this.split])) if (m[0]) n += this.piece(Buffer.from(m[0], "utf8").toString("latin1"));
    return n;
  }

  /** A merge's rank. gpt-tokenizer 3.4.0 keeps the 9 tokens that start with a byte-order mark (EF BB BF) as bytes
   * and looks UTF-8 bytes up as text through a `TextDecoder`, which drops a leading byte-order mark: so those tokens
   * are never found, and other UTF-8 bytes that start with one get the rank of what follows it. */
  private rankOf(b: string): number {
    if (this.split === "gpt-tokenizer-3" && b.startsWith(BOM) && isUtf8(b)) {
      const rest = b.slice(3);
      return rest === "" || rest.startsWith(BOM) ? BIG : this.ranks.get(rest) ?? BIG;
    }
    return this.ranks.get(b) ?? BIG;
  }

  /** tiktoken's `byte_pair_merge`: merge the adjacent pair of lowest rank until none is in the vocabulary. */
  private piece(p: string): number {
    if (this.ranks.has(p) && !(this.split === "gpt-tokenizer-3" && p.startsWith(BOM))) return 1;
    const parts: [number, number][] = [];
    for (let i = 0; i <= p.length; i++) parts.push([i, BIG]);
    for (let i = 0; i + 1 < p.length; i++) parts[i][1] = this.rankOf(p.slice(i, i + 2));
    const rank = (i: number): number => (i + 3 < parts.length ? this.rankOf(p.slice(parts[i][0], parts[i + 3][0])) : BIG);
    while (parts.length > 1) {
      let at = 0;
      let low = BIG;
      for (let i = 0; i < parts.length - 1; i++) if (parts[i][1] < low) [low, at] = [parts[i][1], i];
      if (low === BIG) break;
      if (at > 0) parts[at - 1][1] = rank(at - 1);
      parts[at][1] = rank(at);
      parts.splice(at + 1, 1);
    }
    return parts.length - 1;
  }
}

const cached = new Map<Split, Tokenizer | null>();

/** The vocabulary at `VOCAB` with this split, read once per process; null when it isn't there. */
export function shared(split: Split = "tiktoken"): Tokenizer | null {
  if (!cached.has(split)) cached.set(split, Tokenizer.load(VOCAB, split));
  return cached.get(split)!;
}
