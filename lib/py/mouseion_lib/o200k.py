"""o200k_base token counts (tiktoken's BPE: the pre-tokenizer pattern, then byte-pair merges by rank), for the entries
whose original counts with o200k_base (decision 26 (4)). The twin of lib/rs `o200k` and lib/ts `o200k`.

The vocabulary is OpenAI's public `o200k_base.tiktoken` (MIT; sha256 446a9538…1a2d) in `lib/data/`, not in git
(how to get it: lib/README.md). The standard library's `re` has no Unicode property classes, so
the pattern's classes (`\\p{L}`, `\\p{Lu}`, …, and `\\s` as Unicode White_Space, as in Rust's and JavaScript's regular
expressions) are spelt out as code point ranges from `unicodedata` when the tokenizer is first built.

Three ways to split the text before the merges: `tiktoken` (tiktoken's own o200k_base pattern; Copilot CLI);
`gpt-tokenizer` (the npm package gpt-tokenizer's o200k_base as Continue CLI 1.5.47 bundles it, which splits with its
cl100k-style pattern, flags `giu`, and refuses the special tokens by default: `count` raises `ValueError`, as its
`encode` throws); and `gpt-tokenizer-3` (gpt-tokenizer 3.4.0's o200k_base as MiniMax Code 0.7.10 calls it,
`countTokens(text, {allowedSpecial: "all"})`: tiktoken's pattern with JavaScript's `\\s` and no "ſ" folding, special
tokens found only where its sticky pattern finds them, and the byte-order-mark quirk of its byte lookups).
"""
from __future__ import annotations

import base64
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

VOCAB = Path(__file__).resolve().parents[2] / "data" / "o200k_base.tiktoken"

# Unicode White_Space (PropList.txt), what `\s` means in Rust's and JavaScript's Unicode regular expressions
WHITE = [(0x09, 0x0D), (0x20, 0x20), (0x85, 0x85), (0xA0, 0xA0), (0x1680, 0x1680), (0x2000, 0x200A), (0x2028, 0x2029),
         (0x202F, 0x202F), (0x205F, 0x205F), (0x3000, 0x3000)]
# what `\s` means in JavaScript (WhiteSpace and LineTerminator: U+FEFF in, U+0085 out), gpt-tokenizer's split
JS_SPACE = [(0x09, 0x0D), (0x20, 0x20), (0xA0, 0xA0), (0x1680, 0x1680), (0x2000, 0x200A), (0x2028, 0x2029),
            (0x202F, 0x202F), (0x205F, 0x205F), (0x3000, 0x3000), (0xFEFF, 0xFEFF)]


def _ranges(cats: tuple[str, ...]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for cp in range(sys.maxunicode + 1):
        if unicodedata.category(chr(cp)).startswith(cats):
            if out and out[-1][1] == cp - 1:
                out[-1] = (out[-1][0], cp)
            else:
                out.append((cp, cp))
    return out


def _cls(ranges: list[tuple[int, int]]) -> str:
    esc = lambda cp: f"\\U{cp:08x}"
    return "".join(esc(a) if a == b else f"{esc(a)}-{esc(b)}" for a, b in ranges)


BOM = b"\xef\xbb\xbf"
SPECIAL = ("<|endoftext|>", "<|fim_prefix|>", "<|fim_middle|>", "<|fim_suffix|>", "<|im_start|>", "<|im_end|>",
           "<|im_sep|>", "<|endofprompt|>")


@lru_cache(maxsize=3)
def _pattern(split: str = "tiktoken") -> re.Pattern[str]:
    L, N = _cls(_ranges(("L",))), _cls(_ranges(("N",)))
    if split == "gpt-tokenizer":
        s = _cls(JS_SPACE)
        return re.compile("|".join([
            "(?i:'s|'t|'re|'ve|'m|'ll|'d)",
            f"[^\\r\\n{L}{N}]?[{L}]+",
            f"[{N}]{{1,3}}",
            f" ?[^{s}{L}{N}]+[\\r\\n]*",
            f"[{s}]*[\\r\\n]+",
            f"[{s}]+(?![^{s}])",
            f"[{s}]+",
        ]))
    if split not in ("tiktoken", "gpt-tokenizer-3"):
        raise ValueError(f"unknown split {split}")
    upper = _cls(_ranges(("Lu", "Lt", "Lm", "Lo", "M")))
    lower = _cls(_ranges(("Ll", "Lm", "Lo", "M")))
    if split == "tiktoken":
        s, contr = _cls(WHITE), "(?i:'s|'t|'re|'ve|'m|'ll|'d)?"
    else:
        s, contr = _cls(JS_SPACE), "(?:'(?:[sS]|[dD]|[mM]|[tT]|[lL][lL]|[vV][eE]|[rR][eE]))?"
    return re.compile("|".join([
        f"[^\\r\\n{L}{N}]?[{upper}]*[{lower}]+{contr}",
        f"[^\\r\\n{L}{N}]?[{upper}]+[{lower}]*{contr}",
        f"[{N}]{{1,3}}",
        f" ?[^{s}{L}{N}]+[\\r\\n/]*",
        f"[{s}]*[\\r\\n]+",
        f"[{s}]+(?![^{s}])",
        f"[{s}]+",
    ]))


@lru_cache(maxsize=2)
def _ranks(path: str) -> dict[bytes, int] | None:
    try:
        text = Path(path).read_text()
    except OSError:
        return None
    ranks = {}
    for line in text.splitlines():
        tok, rank = line.split(" ", 1)
        ranks[base64.b64decode(tok)] = int(rank)
    return ranks


class Tokenizer:
    def __init__(self, ranks: dict[bytes, int], split: str = "tiktoken"):
        self.ranks = ranks
        self.split = split
        self.re = _pattern(split)

    @classmethod
    def load(cls, path: str | Path = VOCAB, split: str = "tiktoken") -> "Tokenizer | None":
        """The vocabulary from `path` (lines `<base64 token> <rank>`), or None if it can't be read."""
        ranks = _ranks(str(path))
        return None if ranks is None else cls(ranks, split)

    def count(self, text: str) -> int:
        if self.split == "gpt-tokenizer":
            for sp in SPECIAL:
                if sp in text:
                    raise ValueError(f"Disallowed special token found: {sp}")
        if self.split != "gpt-tokenizer-3":
            return self._plain(text)
        # allowedSpecial "all", as gpt-tokenizer 3.4.0's countNative finds them: its special-token pattern is sticky,
        # so a special token counts as one only where it starts the text or follows one directly, and then the text up
        # to twice that offset is counted first (`i.index + s`); anywhere else it is plain text
        # (offsets are UTF-16 units, as in JavaScript; a pair split in two becomes U+FFFD, as TextEncoder makes it)
        units = text.encode("utf-16-le", "surrogatepass")
        cut = lambda a, b: units[2 * a:2 * b].decode("utf-16-le", "replace")
        size = len(units) // 2
        n, r = 0, 0
        while True:
            rest = cut(r, size)
            sp = next((t for t in SPECIAL if rest.startswith(t)), None)
            o = size if sp is None else min(2 * r, size)
            n += self._plain(cut(min(r, o), o))
            if sp is None:
                return n
            n += 1
            r = 2 * r + len(sp)

    def _plain(self, text: str) -> int:
        return sum(self._piece(m.group(0).encode()) for m in self.re.finditer(text) if m.group(0))

    def _rank(self, b: bytes) -> int:
        """A merge's rank. gpt-tokenizer 3.4.0 keeps the 9 tokens that start with a byte-order mark (EF BB BF) as
        bytes and looks UTF-8 bytes up as text through a `TextDecoder`, which drops a leading byte-order mark: so those
        tokens are never found, and other UTF-8 bytes that start with one get the rank of what follows it."""
        big = 1 << 32
        if self.split == "gpt-tokenizer-3" and b.startswith(BOM):
            try:
                b.decode("utf-8")
            except UnicodeDecodeError:
                return self.ranks.get(b, big)
            rest = b[3:]
            return big if not rest or rest.startswith(BOM) else self.ranks.get(rest, big)
        return self.ranks.get(b, big)

    def _piece(self, p: bytes) -> int:
        """tiktoken's `byte_pair_merge`: merge the adjacent pair of lowest rank until none is in the vocabulary."""
        if p in self.ranks and not (self.split == "gpt-tokenizer-3" and p.startswith(BOM)):
            return 1
        big = 1 << 32
        parts = [[i, big] for i in range(len(p) + 1)]
        for i in range(len(p) - 1):
            parts[i][1] = self._rank(p[i:i + 2])

        def rank(i: int) -> int:
            return self._rank(p[parts[i][0]:parts[i + 3][0]]) if i + 3 < len(parts) else big

        while len(parts) > 1:
            at, low = 0, big
            for i in range(len(parts) - 1):
                if parts[i][1] < low:
                    low, at = parts[i][1], i
            if low == big:
                break
            if at > 0:
                parts[at - 1][1] = rank(at - 1)
            parts[at][1] = rank(at)
            del parts[at + 1]
        return len(parts) - 1


@lru_cache(maxsize=3)
def shared(split: str = "tiktoken") -> Tokenizer | None:
    """The vocabulary at `VOCAB` with this split, read once per process; None when it isn't there."""
    return Tokenizer.load(VOCAB, split)
