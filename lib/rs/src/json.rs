//! JSON as most entries' clients write it: compact, members in the order given, strings with only `"`, `\` and
//! characters below U+0020 escaped (serde_json's escape table equals Fausth's `quote`); and `diff`, comparing by
//! member name.

use fausth::value::{number, quote, Map, Value};

/// Compact JSON of `v`, members in their stored order.
pub fn write(v: &Value) -> String {
    let mut out = String::new();
    put(v, &mut out);
    out
}

fn put(v: &Value, out: &mut String) {
    match v {
        Value::Null => out.push_str("null"),
        Value::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Value::Number(x) => out.push_str(&number(*x).unwrap_or_else(|_| "null".into())),
        Value::String(s) => quote(s, out),
        Value::Array(items) => {
            out.push('[');
            for (i, x) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                put(x, out);
            }
            out.push(']');
        }
        Value::Object(m) => {
            out.push('{');
            for (i, (k, x)) in m.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                quote(k, out);
                out.push(':');
                put(x, out);
            }
            out.push('}');
        }
    }
}

/// An object from members in this order (request bodies have no array-index member names, which Fausth's `Map`
/// would move first).
pub fn obj<const N: usize>(members: [(&str, Value); N]) -> Value {
    let mut m = Map::new();
    for (k, v) in members {
        m.insert(k, v);
    }
    Value::Object(m)
}

pub fn s(text: &str) -> Value {
    Value::from(text)
}

/// Differences listed per request.
pub const LIMIT: usize = 20;

/// The places where `a` (the copy's) and `b` (the original's, named `theirs`) differ, as `path: …` lines (objects
/// compared by member name, not order), at most `LIMIT`, values shown up to `width` characters.
pub fn diff(a: &Value, b: &Value, theirs: &str, path: &str, out: &mut Vec<String>, width: usize) {
    if out.len() >= LIMIT {
        return;
    }
    match (a, b) {
        (Value::Object(x), Value::Object(y)) => {
            for (k, va) in x.iter() {
                match y.get(k) {
                    Some(vb) => diff(va, vb, theirs, &format!("{path}.{k}"), out, width),
                    None => out.push(format!("{path}.{k}: only in the copy's")),
                }
            }
            for k in y.keys() {
                if x.get(k).is_none() {
                    out.push(format!("{path}.{k}: only in {theirs}'s"));
                }
            }
        }
        (Value::Array(x), Value::Array(y)) => {
            if x.len() != y.len() {
                out.push(format!("{path}: length {} (copy) vs {} ({theirs})", x.len(), y.len()));
            }
            for (i, (va, vb)) in x.iter().zip(y.iter()).enumerate() {
                diff(va, vb, theirs, &format!("{path}[{i}]"), out, width);
            }
        }
        _ if a == b => {}
        _ => {
            let show = |v: &Value| {
                let t = write(v);
                if t.chars().count() > width {
                    format!("{}...", t.chars().take(width - 3).collect::<String>())
                } else {
                    t
                }
            };
            out.push(format!("{path}: {} (copy) vs {} ({theirs})", show(a), show(b)));
        }
    }
}
