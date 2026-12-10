//! o200k_base token counts (tiktoken's BPE: the pre-tokenizer pattern, then byte-pair merges by rank), for the
//! entries whose original counts with o200k_base (decision 26 (4): Continue CLI and MiniMax Code through
//! gpt-tokenizer; Copilot CLI, Goose, omp). Moved here from Copilot CLI's copy (`src/tok.rs`, 2026-11-30). The
//! vocabulary is OpenAI's public `o200k_base.tiktoken` (MIT; sha256 446a9538…1a2d) in `lib/data/`, not in git
//! (how to get it: lib/README.md). The twin of lib/py `o200k` and lib/ts `o200k`.

use fancy_regex::Regex;
use std::collections::HashMap;

const PATTERN: &str = concat!(
    r"[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?i:'s|'t|'re|'ve|'m|'ll|'d)?",
    r"|[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?i:'s|'t|'re|'ve|'m|'ll|'d)?",
    r"|\p{N}{1,3}",
    r"| ?[^\s\p{L}\p{N}]+[\r\n/]*",
    r"|\s*[\r\n]+",
    r"|\s+(?!\S)",
    r"|\s+",
);

/// gpt-tokenizer's o200k_base split (its cl100k-style pattern, flags `giu`); `\s` as JavaScript has it.
const GPT_TOKENIZER: &str = concat!(
    r"(?i:'s|'t|'re|'ve|'m|'ll|'d)",
    r"|[^\r\n\p{L}\p{N}]?\p{L}+",
    r"|\p{N}{1,3}",
    r"| ?[^\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}\p{L}\p{N}]+[\r\n]*",
    r"|[\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}]*[\r\n]+",
    r"|[\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}]+(?![^\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}])",
    r"|[\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}]+",
);

/// gpt-tokenizer 3.4.0's o200k_base split: tiktoken's pattern, flags `gu` (`\s` as JavaScript has it, no "ſ" folding).
const GPT_TOKENIZER_3: &str = concat!(
    r"[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?:'(?:[sS]|[dD]|[mM]|[tT]|[lL][lL]|[vV][eE]|[rR][eE]))?",
    r"|[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?:'(?:[sS]|[dD]|[mM]|[tT]|[lL][lL]|[vV][eE]|[rR][eE]))?",
    r"|\p{N}{1,3}",
    r"| ?[^\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}\p{L}\p{N}]+[\r\n/]*",
    r"|[\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}]*[\r\n]+",
    r"|[\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}]+(?![^\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}])",
    r"|[\t-\r \u{a0}\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}\u{feff}]+",
);

const BOM: &[u8] = b"\xef\xbb\xbf";

/// The special tokens gpt-tokenizer refuses by default.
pub const SPECIAL: [&str; 8] = [
    "<|endoftext|>",
    "<|fim_prefix|>",
    "<|fim_middle|>",
    "<|fim_suffix|>",
    "<|im_start|>",
    "<|im_end|>",
    "<|im_sep|>",
    "<|endofprompt|>",
];

/// How the text is split before the merges: tiktoken's o200k_base pattern (Copilot CLI's Rust runtime); the npm
/// package gpt-tokenizer's o200k_base as Continue CLI 1.5.47 bundles it, which splits with its cl100k-style pattern
/// and refuses the special tokens (`try_count` is an error, as its `encode` throws); or gpt-tokenizer 3.4.0's
/// o200k_base as MiniMax Code 0.7.10 calls it (`countTokens(text, {allowedSpecial: "all"})`): tiktoken's pattern with
/// JavaScript's `\s`, special tokens found only where its sticky pattern finds them, and the byte-order-mark quirk of
/// its byte lookups.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Split {
    Tiktoken,
    GptTokenizer,
    GptTokenizer3,
}

pub struct Tokenizer {
    ranks: std::sync::Arc<HashMap<Vec<u8>, u32>>,
    re: Regex,
    split: Split,
}

fn b64(s: &str) -> Option<Vec<u8>> {
    let val = |c: u8| -> Option<u32> {
        Some(match c {
            b'A'..=b'Z' => (c - b'A') as u32,
            b'a'..=b'z' => (c - b'a' + 26) as u32,
            b'0'..=b'9' => (c - b'0' + 52) as u32,
            b'+' => 62,
            b'/' => 63,
            _ => return None,
        })
    };
    let bytes: Vec<u8> = s.bytes().filter(|c| *c != b'=').collect();
    let mut out = Vec::new();
    for chunk in bytes.chunks(4) {
        let mut acc = 0u32;
        for (i, c) in chunk.iter().enumerate() {
            acc |= val(*c)? << (18 - 6 * i);
        }
        let n = chunk.len() * 6 / 8;
        for i in 0..n {
            out.push((acc >> (16 - 8 * i)) as u8);
        }
    }
    Some(out)
}

impl Tokenizer {
    /// The vocabulary from `path` (lines `<base64 token> <rank>`), or None if it can't be read.
    pub fn load(path: &str) -> Option<Self> {
        Self::load_split(path, Split::Tiktoken)
    }

    pub fn load_split(path: &str, split: Split) -> Option<Self> {
        let text = std::fs::read_to_string(path).ok()?;
        let mut ranks = HashMap::with_capacity(200_000);
        for line in text.lines() {
            let (tok, rank) = line.split_once(' ')?;
            ranks.insert(b64(tok)?, rank.trim().parse().ok()?);
        }
        Self::with_ranks(std::sync::Arc::new(ranks), split)
    }

    fn with_ranks(ranks: std::sync::Arc<HashMap<Vec<u8>, u32>>, split: Split) -> Option<Self> {
        let pattern = match split {
            Split::Tiktoken => PATTERN,
            Split::GptTokenizer => GPT_TOKENIZER,
            Split::GptTokenizer3 => GPT_TOKENIZER_3,
        };
        Some(Tokenizer { ranks, re: Regex::new(pattern).ok()?, split })
    }

    /// The count, or gpt-tokenizer's error for a special token in the text (the tiktoken split counts it as text).
    pub fn try_count(&self, text: &str) -> Result<usize, String> {
        if self.split == Split::GptTokenizer {
            if let Some(sp) = SPECIAL.iter().find(|sp| text.contains(*sp)) {
                return Err(format!("Disallowed special token found: {sp}"));
            }
        }
        Ok(self.count(text))
    }

    pub fn count(&self, text: &str) -> usize {
        if self.split != Split::GptTokenizer3 {
            return self.plain(text);
        }
        // allowedSpecial "all", as gpt-tokenizer 3.4.0's countNative finds them: its special-token pattern is sticky,
        // so a special token counts as one only where it starts the text or follows one directly, and then the text up
        // to twice that offset is counted first (`i.index + s`); anywhere else it is plain text. (Offsets are UTF-16
        // units in JavaScript: twice an offset is taken in units, then mapped back to bytes.)
        let units: Vec<u16> = text.encode_utf16().collect();
        let mut n = 0;
        let mut r = 0usize;
        loop {
            let at = String::from_utf16_lossy(&units[r.min(units.len())..]);
            let sp = SPECIAL.iter().find(|t| at.starts_with(**t));
            let end = match sp {
                Some(_) => (2 * r).min(units.len()),
                None => units.len(),
            };
            n += self.plain(&String::from_utf16_lossy(&units[r.min(end)..end]));
            match sp {
                None => return n,
                Some(t) => {
                    n += 1;
                    r = 2 * r + t.len();
                }
            }
        }
    }

    fn plain(&self, text: &str) -> usize {
        let mut n = 0;
        let mut at = 0;
        while at < text.len() {
            let Ok(Some(m)) = self.re.find_from_pos(text, at) else { break };
            if m.end() == m.start() {
                at += text[at..].chars().next().map_or(1, char::len_utf8);
                continue;
            }
            n += self.piece(m.as_str().as_bytes());
            at = m.end();
        }
        n
    }

    /// A merge's rank. gpt-tokenizer 3.4.0 keeps the 9 tokens that start with a byte-order mark (EF BB BF) as bytes
    /// and looks UTF-8 bytes up as text through a `TextDecoder`, which drops a leading byte-order mark: so those tokens
    /// are never found, and other UTF-8 bytes that start with one get the rank of what follows it.
    fn rank_of(&self, b: &[u8]) -> u32 {
        if self.split == Split::GptTokenizer3 && b.starts_with(BOM) && std::str::from_utf8(b).is_ok() {
            let rest = &b[3..];
            if rest.is_empty() || rest.starts_with(BOM) {
                return u32::MAX;
            }
            return *self.ranks.get(rest).unwrap_or(&u32::MAX);
        }
        *self.ranks.get(b).unwrap_or(&u32::MAX)
    }

    /// tiktoken's `byte_pair_merge`: merge the adjacent pair of lowest rank until none is in the vocabulary.
    fn piece(&self, p: &[u8]) -> usize {
        if self.ranks.contains_key(p) && !(self.split == Split::GptTokenizer3 && p.starts_with(BOM)) {
            return 1;
        }
        let mut parts: Vec<(usize, u32)> = (0..=p.len()).map(|i| (i, u32::MAX)).collect();
        let rank = |parts: &[(usize, u32)], i: usize| -> u32 {
            if i + 3 < parts.len() {
                self.rank_of(&p[parts[i].0..parts[i + 3].0])
            } else {
                u32::MAX
            }
        };
        for i in 0..p.len().saturating_sub(1) {
            parts[i].1 = self.rank_of(&p[i..i + 2]);
        }
        loop {
            if parts.len() == 1 {
                break;
            }
            let (mut min, mut at) = (u32::MAX, 0);
            for (i, &(_, r)) in parts[..parts.len() - 1].iter().enumerate() {
                if r < min {
                    min = r;
                    at = i;
                }
            }
            if min == u32::MAX {
                break;
            }
            if at > 0 {
                parts[at - 1].1 = rank(&parts, at - 1);
            }
            parts[at].1 = rank(&parts, at);
            parts.remove(at + 1);
        }
        parts.len() - 1
    }
}

/// `lib/data/o200k_base.tiktoken`.
pub const VOCAB: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../data/o200k_base.tiktoken");

/// The vocabulary at `VOCAB` with tiktoken's split, read once per process; None when it isn't there.
pub fn shared() -> Option<&'static Tokenizer> {
    static T: std::sync::OnceLock<Option<Tokenizer>> = std::sync::OnceLock::new();
    T.get_or_init(|| Tokenizer::load(VOCAB)).as_ref()
}

/// The same vocabulary with gpt-tokenizer 3.4.0's split.
pub fn shared_gpt_tokenizer_3() -> Option<&'static Tokenizer> {
    static T: std::sync::OnceLock<Option<Tokenizer>> = std::sync::OnceLock::new();
    T.get_or_init(|| shared().and_then(|t| Tokenizer::with_ranks(t.ranks.clone(), Split::GptTokenizer3))).as_ref()
}

/// The same vocabulary with gpt-tokenizer's split.
pub fn shared_gpt_tokenizer() -> Option<&'static Tokenizer> {
    static T: std::sync::OnceLock<Option<Tokenizer>> = std::sync::OnceLock::new();
    T.get_or_init(|| shared().and_then(|t| Tokenizer::with_ranks(t.ranks.clone(), Split::GptTokenizer))).as_ref()
}
