//! Comparing the copy's request with the recorded one: JSON first (members by name), then byte for byte. The twin of
//! lib/py/mouseion_lib/compare.py.

use crate::json::{diff, LIMIT};
use fausth::value::{quote, Value};

/// Where two texts first differ, with 60 characters on each side (JSON-quoted).
pub fn first_byte_difference(a: &str, b: &str, theirs: &str) -> String {
    let (ca, cb): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
    let mut i = 0;
    while i < ca.len() && i < cb.len() && ca[i] == cb[i] {
        i += 1;
    }
    let at = |c: &[char]| {
        let t: String = c[i.saturating_sub(60).min(c.len())..(i + 60).min(c.len())].iter().collect();
        let mut q = String::new();
        quote(&t, &mut q);
        q
    };
    format!("bytes differ at offset {i}: ...{} (copy) vs ...{} ({theirs})", at(&ca), at(&cb))
}

/// `Tally::compare_with`'s options.
#[derive(Default)]
pub struct Opt<'a> {
    pub note: &'a str,
    pub extra: Vec<String>,
    pub strict: bool,
}

/// The comparisons of one replay, as report lines: `<label>: identical, same bytes`, `<label>: identical JSON (bytes
/// differ at offset …)` or `<label>: <n> differences` and the differences indented. Counts feed the verdict lines.
pub struct Tally {
    pub theirs: String,
    pub width: usize,
    pub lines: Vec<String>,
    pub compared: usize,
    pub same_bytes: usize,
    pub problems: usize,
}

impl Tally {
    pub fn new(theirs: &str) -> Self {
        Tally { theirs: theirs.to_owned(), width: 160, lines: Vec::new(), compared: 0, same_bytes: 0, problems: 0 }
    }

    /// One request: true when the JSON is the same (bytes may still differ).
    pub fn compare(&mut self, label: &str, mine: &Value, mine_text: &str, recorded: &Value, recorded_text: &str) -> bool {
        self.compare_with(label, mine, mine_text, recorded, recorded_text, Opt::default())
    }

    /// `compare` with options: `note` ends the request's line (` [HTTP 500]`); `extra` are further differences the
    /// entry found (headers), listed and counted with the body's; `strict`: the same JSON in other bytes is a problem
    /// too (entries whose bodies must match byte for byte). The twin of TypeScript's `compare(…, opt)`.
    pub fn compare_with(&mut self, label: &str, mine: &Value, mine_text: &str, recorded: &Value, recorded_text: &str, opt: Opt) -> bool {
        self.compared += 1;
        let mut d = Vec::new();
        diff(mine, recorded, &self.theirs, "$", &mut d, self.width);
        d.extend(opt.extra);
        let note = opt.note;
        if !d.is_empty() {
            self.problems += 1;
            self.lines.push(format!("{label}: {}{} differences{note}", d.len(), if d.len() >= LIMIT { "+" } else { "" }));
            self.lines.extend(d.into_iter().map(|x| format!("  {x}")));
            return false;
        }
        if mine_text == recorded_text {
            self.same_bytes += 1;
            self.lines.push(format!("{label}: identical, same bytes{note}"));
            return true;
        }
        self.lines.push(format!("{label}: identical JSON ({}){note}", first_byte_difference(mine_text, recorded_text, &self.theirs)));
        if opt.strict {
            self.problems += 1;
            return false;
        }
        true
    }

    /// A problem that isn't a request's difference (the run stopped, requests left over).
    pub fn problem(&mut self, line: String) {
        self.problems += 1;
        self.lines.push(line);
    }
}
