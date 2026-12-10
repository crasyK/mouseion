//! The harness file around the Fausth engine. The twin of lib/py/mouseion_lib/harness.py.

use crate::json::{obj, s};
use fausth::harness::{fill_host_values, read_harness_file};
use fausth::value::{Map, Value};
use fausth::{harness_errors, Harness, Log};

/// A harness file as a document, its `$include`s resolved (§2, Fausth 0.7.3), not yet checked.
pub fn read(path: &str) -> Result<Value, String> {
    read_harness_file(std::path::Path::new(path))
}

/// Read a harness file (`$include`s resolved), fill the host's values (§2.1), and refuse an invalid one.
pub fn load(path: &str, values: &Map) -> Result<Harness, String> {
    load_with(path, values, &[])
}

/// `load` with hooks' conditions set first: each `(id, when)` replaces that hook's `when` (Fausth 0.7.4 §5.5), as the
/// original's own setting (a configured threshold or window) changes its trigger. The file is checked after, so an
/// invalid condition is refused; a hook id the file doesn't have is an error. The twin of Python's `load(…, when=)`.
pub fn load_with(path: &str, values: &Map, when: &[(&str, Value)]) -> Result<Harness, String> {
    let mut h = read(path)?;
    for (id, cond) in when {
        set_when(&mut h, id, cond.clone())?;
    }
    let errors = harness_errors(&h);
    if !errors.is_empty() {
        return Err(errors.join("; "));
    }
    let filled = fill_host_values(&h, values)?;
    let errors = harness_errors(&filled);
    if !errors.is_empty() {
        return Err(errors.join("; "));
    }
    Ok(Harness::new(filled))
}

/// The prompt as the harness file holds it (placeholders unfilled): the template `template_values` reads against.
pub fn prompt_template(path: &str) -> Result<String, String> {
    Ok(read(path)?.get_str("prompt").unwrap_or("").to_owned())
}

enum Piece<'a> {
    Text(&'a str),
    Name(&'a str),
}

/// The host values a rendered text shows, read against its template (`${NAME}` placeholders, names `[A-Z_]+`): each
/// value one line (no `\n`), or any text for the names in `multiline`; `lazy` makes the values match as little as
/// they can (otherwise as much), backtracking as a regular expression would. A name in several places must have one
/// value (an error otherwise); the values in a `Map`, as `load` takes them. `None` when the text doesn't fit the template. The twin of TypeScript's
/// `templateValues`.
pub fn template_values(text: &str, template: &str, multiline: &[&str], lazy: bool) -> Result<Option<Map>, String> {
    let mut pieces = Vec::new();
    let mut rest = template;
    while let Some(i) = rest.find("${") {
        let tail = &rest[i + 2..];
        let end = tail.find('}').filter(|&j| j > 0 && tail[..j].bytes().all(|b| b.is_ascii_uppercase() || b == b'_'));
        match end {
            Some(j) => {
                pieces.push(Piece::Text(&rest[..i]));
                pieces.push(Piece::Name(&tail[..j]));
                rest = &tail[j + 1..];
            }
            None => {
                pieces.push(Piece::Text(&rest[..i + 2]));
                rest = tail;
            }
        }
    }
    pieces.push(Piece::Text(rest));
    fn go<'t>(pieces: &[Piece], text: &'t str, at: usize, multi: &[&str], lazy: bool, out: &mut Vec<&'t str>) -> bool {
        match pieces.first() {
            None => at == text.len(),
            Some(Piece::Text(t)) => text[at..].starts_with(t) && go(&pieces[1..], text, at + t.len(), multi, lazy, out),
            Some(Piece::Name(n)) => {
                let span = &text[at..];
                let limit = if multi.contains(n) { span.len() } else { span.find('\n').unwrap_or(span.len()) };
                let mut ends: Vec<usize> = (0..=limit).filter(|&k| span.is_char_boundary(k)).collect();
                if let Some(Piece::Text(t)) = pieces.get(1) {
                    ends.retain(|&k| span[k..].starts_with(t));
                }
                if !lazy {
                    ends.reverse();
                }
                for k in ends {
                    out.push(&span[..k]);
                    if go(&pieces[1..], text, at + k, multi, lazy, out) {
                        return true;
                    }
                    out.pop();
                }
                false
            }
        }
    }
    let mut found = Vec::new();
    if !go(&pieces, text, 0, multiline, lazy, &mut found) {
        return Ok(None);
    }
    let names = pieces.iter().filter_map(|p| if let Piece::Name(n) = p { Some(*n) } else { None });
    let mut values = Map::new();
    for (n, v) in names.zip(found) {
        match values.get_str(n) {
            Some(old) if old != v => return Err(format!("host value {n} differs between its places")),
            Some(_) => {}
            None => values.insert(n, Value::from(v)),
        }
    }
    Ok(Some(values))
}

/// Replace the `when` of the hook with this id (an error when there is none).
pub fn set_when(h: &mut Value, id: &str, when: Value) -> Result<(), String> {
    let hooks = h.as_object_mut().and_then(|o| o.get_mut("hooks")).ok_or("the harness has no hooks")?;
    let Value::Array(hooks) = hooks else { return Err("hooks is not a list".into()) };
    let hook = hooks
        .iter_mut()
        .find(|x| x.get_str("id") == Some(id))
        .and_then(Value::as_object_mut)
        .ok_or_else(|| format!("no hook {id}"))?;
    hook.insert("when", when);
    Ok(())
}

/// The `when` of the hook with this id in the file at `path`, with `bound` added to its `tokens` count's `min`, which
/// becomes a list of bounds (Fausth 0.7.5 §5.5: the count reaches the smallest), as the original's own setting (a
/// configured threshold) adds one to the file's own; for `load_with`'s `when`. An error when the hook has no single
/// `tokens` count with a `min`.
pub fn when_with_bound(path: &str, id: &str, bound: Value) -> Result<Value, String> {
    let doc = read(path)?;
    let hook = doc
        .get("hooks")
        .and_then(Value::as_array)
        .and_then(|hs| hs.iter().find(|x| x.get_str("id") == Some(id)))
        .ok_or_else(|| format!("invalid harness: no hook {id}"))?;
    let given = hook.get("when").cloned();
    let mut list = match &given {
        Some(Value::Array(l)) => l.clone(),
        Some(one) => vec![one.clone()],
        None => Vec::new(),
    };
    let is_min = |c: &Value| c.get_str("count") == Some("tokens") && c.get("min").is_some();
    if list.iter().filter(|c| is_min(c)).count() != 1 {
        return Err(format!("invalid harness: hook {id} has no single tokens count with a min"));
    }
    for c in list.iter_mut().filter(|c| is_min(c)) {
        let o = c.as_object_mut().ok_or("a condition is not an object")?;
        let mut bounds = vec![bound.clone()];
        match o.get("min").cloned() {
            Some(Value::Array(old)) => bounds.extend(old),
            Some(old) => bounds.push(old),
            None => {}
        }
        o.insert("min", Value::Array(bounds));
    }
    Ok(match given {
        Some(Value::Array(_)) => Value::Array(list),
        _ => list.remove(0),
    })
}

/// The `with` of the hook with this id.
pub fn hook_with<'a>(h: &'a Value, id: &str) -> Option<&'a Value> {
    h.get("hooks")?.as_array()?.iter().find(|x| x.get_str("id") == Some(id))?.get("with")
}

/// A binding's answer carrying a hook decision (`result` holds `decision` and its members).
pub fn decision(result: Value) -> Value {
    obj([("ok", Value::Bool(true)), ("result", result)])
}

pub fn allow() -> Value {
    decision(obj([("decision", s("allow"))]))
}

/// The run's end reason (`stop`, `harness_end`, `host_end`, …).
pub fn run_end(log: &Log) -> String {
    log.entries
        .iter()
        .rev()
        .find(|e| e.get_str("type") == Some("run_end"))
        .and_then(|e| e.get_str("reason"))
        .unwrap_or("")
        .to_owned()
}

/// A response for the engine with the attempts the host sent again before it (Fausth 0.7.3 §7 `attempts`: logged,
/// never rendered); none: the response as it is.
pub fn with_attempts(mut v: Value, again: &[String]) -> Value {
    if let (Value::Object(o), false) = (&mut v, again.is_empty()) {
        o.insert("attempts", Value::Array(again.iter().map(|a| s(a)).collect()));
    }
    v
}
