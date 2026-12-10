//! The verdict lines `tools/verify.py` reads, and the report around them. The twin of
//! lib/py/mouseion_lib/verdict.py.
//!
//!   TOKEN-IDENTICAL[ AS FAR AS RECORDED] (<s> of <n> requests also byte-identical[; <extra>]) | NOT TOKEN-IDENTICAL: <k> problem(s)
//!   WIRE-IDENTICAL[ AS FAR AS RECORDED] (…) | NOT WIRE-IDENTICAL… | WIRE: <n> recorded request(s) the copy doesn't send

pub fn token(problems: usize, complete: bool, same_bytes: usize, compared: usize, what: &str, extra: &str) -> String {
    if problems > 0 {
        return format!("NOT TOKEN-IDENTICAL: {problems} problem(s)");
    }
    let far = if complete { "" } else { " AS FAR AS RECORDED" };
    let extra = if extra.is_empty() { String::new() } else { format!("; {extra}") };
    format!("TOKEN-IDENTICAL{far} ({same_bytes} of {compared} {what} also byte-identical{extra})")
}

type Req = (String, String, String);

/// The copy's requests (method, path, body) against every recorded one, in order; on a difference, the first one and
/// two requests around it.
pub fn wire_sequence(expected: &[Req], recorded: &[Req], complete: bool, theirs: &str) -> (bool, Vec<String>) {
    let first = expected.iter().zip(recorded).position(|(a, b)| a != b);
    if first.is_none() && expected.len() == recorded.len() {
        let far = if complete { "" } else { " AS FAR AS RECORDED" };
        return (true, vec![format!("WIRE-IDENTICAL{far} ({} requests)", recorded.len())]);
    }
    let i = first.unwrap_or(expected.len().min(recorded.len()));
    let mut out = vec![format!(
        "NOT WIRE-IDENTICAL: first difference at request {} of {} recorded, {} from the copy",
        i + 1,
        recorded.len(),
        expected.len()
    )];
    let show = |x: Option<&Req>| x.map_or("-".to_owned(), |(m, p, b)| format!("{m} {p} ({} bytes)", b.len()));
    for j in i.saturating_sub(2)..(expected.len().max(recorded.len())).min(i + 3) {
        out.push(format!(
            "  {} {:>3}  copy {:<48} {theirs} {}",
            if j == i { ">" } else { " " },
            j + 1,
            show(expected.get(j)),
            show(recorded.get(j))
        ));
    }
    (false, out)
}

/// Every recorded request is one the copy sent (`how`: by what rules), or how many it doesn't send.
pub fn wire_coverage(problems: usize, unsent: usize, complete: bool, how: &str) -> String {
    if problems > 0 {
        return "NOT WIRE-IDENTICAL".into();
    }
    if unsent > 0 {
        return format!("WIRE: {unsent} recorded request(s) the copy doesn't send");
    }
    format!("WIRE-IDENTICAL{} ({how})", if complete { "" } else { " AS FAR AS RECORDED" })
}

/// The report's lines; `finish` writes them to `--report`, prints them and gives the exit code.
#[derive(Default)]
pub struct Report {
    pub lines: Vec<String>,
}

impl Report {
    pub fn new(head: Vec<String>) -> Self {
        Report { lines: head }
    }

    pub fn add(&mut self, line: impl Into<String>) {
        self.lines.push(line.into());
    }

    pub fn text(&self) -> String {
        format!("{}\n", self.lines.join("\n"))
    }

    pub fn finish(&self, ok: bool, path: Option<&String>) -> Result<i32, String> {
        let out = self.text();
        if let Some(f) = path {
            std::fs::write(f, &out).map_err(|e| e.to_string())?;
        }
        print!("{out}");
        Ok(if ok { 0 } else { 1 })
    }
}
