//! Goose 1.61.1's own logic that decides bytes of later requests, ported from its source (v1.61.1, Apache-2.0,
//! Copyright the goose authors / AAIF; changes: translated into free functions over serde_json values, logging and
//! unrelated branches left out):
//! - oi-kit-provider-types `json.rs`: `parse_tool_arguments` (fenced, tag-wrapped and double-encoded arguments,
//!   repair of unterminated JSON and raw control characters) and `truncation_error_message`;
//! - oi-kit-provider-types `formats/openai.rs`: the errors of a call whose arguments Goose can't use, and
//!   `sanitize_function_name`;
//! - goose `agents/reply_parts.rs` `coerce_tool_arguments` and oi-kit-agent `mcp/mod.rs` `recover_mangled_tool_name`
//!   (`prepare_tool_requests`);
//! - oi-kit-context-management `structured.rs` (`StructuredSummary::parse`) and `prompts/compaction_summary.md`
//!   rendered as minijinja renders it (trim_blocks, lstrip_blocks, output trimmed), written out by hand.
//!
//! serde_json is Goose's own (1.0.154 with `preserve_order`), so values read and written here are Goose's bytes.

use serde_json::{Map as SMap, Value as SValue};

// ---------------------------------------------------------------------------------------------------------------
// Arguments

fn repair_truncated_json(s: &str) -> String {
    let mut repaired = String::with_capacity(s.len() + 8);
    let mut in_string = false;
    let mut escape_next = false;
    let mut closers = Vec::new();
    for c in s.chars() {
        repaired.push(c);
        if in_string {
            if escape_next {
                escape_next = false;
                continue;
            }
            match c {
                '\\' => escape_next = true,
                '"' => in_string = false,
                _ => {}
            }
            continue;
        }
        match c {
            '"' => in_string = true,
            '{' => closers.push('}'),
            '[' => closers.push(']'),
            '}' | ']' if closers.last() == Some(&c) => {
                closers.pop();
            }
            _ => {}
        }
    }
    if in_string {
        if escape_next {
            repaired.push('\\');
        }
        repaired.push('"');
    }
    while let Some(closer) = closers.pop() {
        repaired.push(closer);
    }
    repaired
}

fn json_escape_control_chars_in_string(s: &str) -> String {
    let mut r = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            '\u{0008}' => r.push_str("\\b"),
            '\u{000C}' => r.push_str("\\f"),
            '\n' => r.push_str("\\n"),
            '\r' => r.push_str("\\r"),
            '\t' => r.push_str("\\t"),
            '\u{0000}'..='\u{001F}' => r.push_str(&format!("\\u{:04x}", c as u32)),
            _ => r.push(c),
        }
    }
    r
}

fn safely_parse_json(s: &str) -> Result<SValue, serde_json::Error> {
    match serde_json::from_str(s) {
        Ok(v) => Ok(v),
        Err(_) => {
            for candidate in [repair_truncated_json(s), json_escape_control_chars_in_string(s)] {
                if let Ok(v) = serde_json::from_str(&candidate) {
                    return Ok(v);
                }
            }
            serde_json::from_str(&repair_truncated_json(&json_escape_control_chars_in_string(s)))
        }
    }
}

fn looks_truncated(args: &str) -> bool {
    let trimmed = args.trim_end();
    if trimmed.is_empty() {
        return false;
    }
    let mut in_string = false;
    let mut escape_next = false;
    let mut depth = Vec::new();
    for c in trimmed.chars() {
        if in_string {
            if escape_next {
                escape_next = false;
            } else if c == '\\' {
                escape_next = true;
            } else if c == '"' {
                in_string = false;
            }
            continue;
        }
        match c {
            '"' => in_string = true,
            '{' => depth.push('}'),
            '[' => depth.push(']'),
            '}' | ']' => {
                if depth.last() == Some(&c) {
                    depth.pop();
                } else {
                    return true;
                }
            }
            _ => {}
        }
    }
    in_string || escape_next || !depth.is_empty()
}

fn truncation_error_message(args: &str) -> Option<String> {
    if args.is_empty() || serde_json::from_str::<SValue>(args).is_ok() {
        return None;
    }
    let trimmed = args.trim_end();
    let guidance = if looks_truncated(trimmed) {
        "The model's response was truncated — it hit the output token limit while generating this tool call. \
         Try increasing max_tokens for this provider or breaking the task into smaller steps."
    } else {
        "The model produced malformed tool arguments. Try resending your message or breaking the task into smaller steps."
    };
    let len = trimmed.chars().count();
    let snippet = if len > 80 {
        let tail: Vec<char> = trimmed.chars().rev().take(80).collect();
        format!("…{}", tail.into_iter().rev().collect::<String>())
    } else {
        trimmed.to_owned()
    };
    Some(format!("{guidance}\nReceived {len} characters; cut off at: {snippet}"))
}

fn strip_json_wrapper(args: &str) -> Option<&str> {
    let trimmed = args.trim();
    if let Some(rest) = trimmed.strip_prefix("```") {
        let body = rest.strip_suffix("```")?.trim_start();
        let body = body.strip_prefix("json").or_else(|| body.strip_prefix("JSON")).unwrap_or(body);
        return Some(body.trim());
    }
    if trimmed.starts_with('<') && !trimmed.starts_with("</") {
        let open_end = trimmed.find('>')?;
        let tag_name = trimmed.get(1..open_end)?.split_whitespace().next()?;
        if tag_name.is_empty() || !tag_name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-') {
            return None;
        }
        let closing = format!("</{tag_name}>");
        let body = trimmed.get(open_end + 1..)?.trim_end().strip_suffix(&closing)?;
        return Some(body.trim());
    }
    None
}

fn unwrap_double_encoded_object(value: SValue) -> SValue {
    let SValue::String(s) = &value else { return value };
    let mut current = s.trim().to_string();
    for _ in 0..3 {
        match serde_json::from_str::<SValue>(&current) {
            Ok(inner @ SValue::Object(_)) => return inner,
            Ok(SValue::String(inner)) => current = inner.trim().to_string(),
            _ => break,
        }
    }
    value
}

fn parse_tool_arguments(args: &str) -> Option<SValue> {
    if args.is_empty() {
        return Some(SValue::Object(SMap::new()));
    }
    if let Ok(v) = serde_json::from_str::<SValue>(args) {
        return Some(unwrap_double_encoded_object(v));
    }
    if let Some(inner) = strip_json_wrapper(args) {
        if let Ok(v) = serde_json::from_str::<SValue>(inner) {
            return Some(unwrap_double_encoded_object(v));
        }
        if !looks_truncated(inner) {
            if let Ok(v) = safely_parse_json(inner) {
                return Some(unwrap_double_encoded_object(v));
            }
        }
    }
    if !looks_truncated(args) {
        if let Ok(v) = safely_parse_json(args) {
            return Some(unwrap_double_encoded_object(v));
        }
    }
    None
}

fn describe(value: &SValue) -> &'static str {
    match value {
        SValue::Array(_) => "an array",
        SValue::String(_) => "a string",
        SValue::Number(_) => "a number",
        SValue::Bool(_) => "a boolean",
        SValue::Null => "null",
        SValue::Object(_) => "an object",
    }
}

/// What Goose makes of one streamed call (`response_to_streaming_message`): its arguments, or the error its tool
/// request carries (`length`: the reply ended at the output limit, which fails every call of the reply).
pub fn call_arguments(name: &str, id: &str, raw: &str, length: bool) -> Result<SValue, String> {
    if length {
        return Err(format!(
            "Tool arguments for {name} (id {id}) were truncated because the model reached its output token limit"
        ));
    }
    if raw.is_empty() {
        return Ok(SValue::Object(SMap::new()));
    }
    match parse_tool_arguments(raw) {
        Some(v) if v.is_object() => Ok(v),
        Some(other) => Err(format!(
            "Tool arguments for {name} (id {id}) must be a JSON object, got {}. Raw arguments: '{raw}'",
            describe(&other)
        )),
        None => Err(truncation_error_message(raw)
            .unwrap_or_else(|| format!("Could not interpret tool use parameters for id {id}"))),
    }
}

fn try_coerce_number(s: &str) -> SValue {
    match s.parse::<f64>() {
        Ok(n) if n.fract() == 0.0 && n >= i64::MIN as f64 && n <= i64::MAX as f64 => SValue::from(n as i64),
        Ok(n) => serde_json::Number::from_f64(n).map(SValue::Number).unwrap_or(SValue::Null),
        Err(_) => SValue::String(s.to_owned()),
    }
}

fn try_coerce_boolean(s: &str) -> SValue {
    match s.to_lowercase().as_str() {
        "true" => SValue::Bool(true),
        "false" => SValue::Bool(false),
        _ => SValue::String(s.to_owned()),
    }
}

fn coerce_value(s: &str, schema: &SValue) -> SValue {
    match schema.get("type") {
        Some(SValue::String(t)) => match t.as_str() {
            "number" | "integer" => try_coerce_number(s),
            "boolean" => try_coerce_boolean(s),
            _ => SValue::String(s.to_owned()),
        },
        Some(SValue::Array(types)) => {
            for t in types {
                if let SValue::String(name) = t {
                    match name.as_str() {
                        "number" | "integer" if s.parse::<f64>().is_ok() => return try_coerce_number(s),
                        "boolean" if matches!(s.to_lowercase().as_str(), "true" | "false") => {
                            return try_coerce_boolean(s)
                        }
                        _ => continue,
                    }
                }
            }
            SValue::String(s.to_owned())
        }
        _ => SValue::String(s.to_owned()),
    }
}

/// `coerce_tool_arguments`: string values of properties the schema types as number, integer or boolean.
pub fn coerce_tool_arguments(args: SMap<String, SValue>, schema: &SValue) -> SMap<String, SValue> {
    let Some(properties) = schema.get("properties").and_then(SValue::as_object) else { return args };
    let mut out = SMap::new();
    for (k, v) in args {
        let v = match (&v, properties.get(&k)) {
            (SValue::String(s), Some(p)) => coerce_value(s, p),
            _ => v,
        };
        out.insert(k, v);
    }
    out
}

/// `recover_mangled_tool_name`: `tools` are the advertised names with their owning extension's key.
pub fn recover_mangled_tool_name(emitted: &str, tools: &[(&str, Option<&str>)]) -> Option<String> {
    let trimmed = emitted.trim();
    let stripped = trimmed.strip_prefix("functions.").or_else(|| trimmed.strip_prefix("functions:")).unwrap_or(trimmed);
    let mut matched: Option<&str> = None;
    for (name, owner) in tools {
        let separator_mangled = name.split_once("__").map(|(e, t)| format!("{e}.{t}"));
        let owner_mangled = owner.map(|o| format!("{o}.{name}"));
        let owner_prefixed = owner.map(|o| format!("{o}__{name}"));
        let matches = stripped == *name
            || separator_mangled.as_deref() == Some(stripped)
            || owner_mangled.as_deref() == Some(stripped)
            || owner_prefixed.as_deref() == Some(stripped);
        if *name == emitted || !matches {
            continue;
        }
        match matched {
            None => matched = Some(name),
            Some(prev) if prev == *name => {}
            Some(_) => return None,
        }
    }
    matched.map(str::to_owned)
}

/// The extension that owns each of the run's eight tools (the `goose_extension` meta of the tools Goose lists).
pub fn tool_owner(name: &str) -> Option<&'static str> {
    match name {
        "analyze" => Some("analyze"),
        "edit" | "read_image" | "shell" | "tree" | "write" => Some("developer"),
        "load_skill" => Some("summon"),
        "todo__todo_write" => Some("todo"),
        _ => None,
    }
}

/// `sanitize_function_name`: characters outside `[a-zA-Z0-9_-]` become `_`, at most 128 characters.
pub fn sanitize_function_name(name: &str) -> String {
    name.chars().map(|c| if c.is_ascii_alphanumeric() || c == '_' || c == '-' { c } else { '_' }).take(128).collect()
}

// ---------------------------------------------------------------------------------------------------------------
// The compaction summary

fn stringify_lenient(v: &SValue) -> String {
    match v {
        SValue::String(s) => s.clone(),
        SValue::Null => String::new(),
        SValue::Object(m) => {
            m.iter().map(|(k, v)| format!("{k}: {}", stringify_lenient(v))).collect::<Vec<_>>().join("; ")
        }
        SValue::Array(a) => a.iter().map(stringify_lenient).collect::<Vec<_>>().join("; "),
        other => other.to_string(),
    }
}

fn string_list(v: Option<&SValue>) -> Vec<String> {
    match v {
        None | Some(SValue::Null) => Vec::new(),
        Some(SValue::Array(items)) => items.iter().map(stringify_lenient).collect(),
        Some(other) => vec![stringify_lenient(other)],
    }
}

fn string_opt(v: Option<&SValue>) -> Option<String> {
    match v {
        None | Some(SValue::Null) => None,
        Some(other) => Some(stringify_lenient(other)),
    }
}

struct File {
    path: String,
    summary: String,
    key_code: Option<String>,
}

#[derive(Default)]
struct Summary {
    user_intent: Vec<String>,
    technical_concepts: Vec<String>,
    files: Vec<File>,
    errors_and_fixes: Vec<String>,
    problem_solving: Vec<String>,
    user_messages: Vec<String>,
    pending_tasks: Vec<String>,
    current_work: Option<String>,
    next_step: Option<String>,
}

fn file_list(v: Option<&SValue>) -> Vec<File> {
    let items = match v {
        None | Some(SValue::Null) => return Vec::new(),
        Some(SValue::Array(items)) => items.clone(),
        Some(other) => vec![other.clone()],
    };
    items
        .into_iter()
        .filter_map(|item| match &item {
            SValue::Object(m) => Some(File {
                path: m.get("path").map(stringify_lenient).unwrap_or_default(),
                summary: m.get("summary").map(stringify_lenient).unwrap_or_default(),
                key_code: string_opt(m.get("key_code")),
            }),
            other => {
                let path = stringify_lenient(other);
                (!path.trim().is_empty()).then_some(File { path, summary: String::new(), key_code: None })
            }
        })
        .collect()
}

impl Summary {
    fn from_value(v: SValue) -> Option<Summary> {
        let m = v.as_object()?;
        let mut s = Summary {
            user_intent: string_list(m.get("user_intent")),
            technical_concepts: string_list(m.get("technical_concepts")),
            files: file_list(m.get("files")),
            errors_and_fixes: string_list(m.get("errors_and_fixes")),
            problem_solving: string_list(m.get("problem_solving")),
            user_messages: string_list(m.get("user_messages")),
            pending_tasks: string_list(m.get("pending_tasks")),
            current_work: string_opt(m.get("current_work")),
            next_step: string_opt(m.get("next_step")),
        };
        let blank = |x: &str| x.trim().is_empty();
        for list in [
            &mut s.user_intent,
            &mut s.technical_concepts,
            &mut s.errors_and_fixes,
            &mut s.problem_solving,
            &mut s.user_messages,
            &mut s.pending_tasks,
        ] {
            list.retain(|x| !blank(x));
        }
        for f in &mut s.files {
            if f.key_code.as_deref().is_some_and(blank) {
                f.key_code = None;
            }
        }
        s.files.retain(|f| !blank(&f.path) || !blank(&f.summary) || f.key_code.is_some());
        if s.current_work.as_deref().is_some_and(blank) {
            s.current_work = None;
        }
        if s.next_step.as_deref().is_some_and(blank) {
            s.next_step = None;
        }
        let empty = s.user_intent.is_empty()
            && s.technical_concepts.is_empty()
            && s.files.is_empty()
            && s.errors_and_fixes.is_empty()
            && s.problem_solving.is_empty()
            && s.user_messages.is_empty()
            && s.pending_tasks.is_empty()
            && s.current_work.is_none()
            && s.next_step.is_none();
        (!empty).then_some(s)
    }

    /// `compaction_summary.md` as minijinja renders it (block lines leave nothing; output trimmed).
    fn render(&self) -> String {
        let mut out = String::from("# Conversation Summary\n\n");
        let list = |out: &mut String, title: &str, items: &[String]| {
            if !items.is_empty() {
                out.push_str(&format!("## {title}\n"));
                for i in items {
                    out.push_str(&format!("- {i}\n"));
                }
                out.push('\n');
            }
        };
        list(&mut out, "User Intent", &self.user_intent);
        list(&mut out, "Technical Concepts", &self.technical_concepts);
        if !self.files.is_empty() {
            out.push_str("## Files + Code\n");
            for f in &self.files {
                if !f.path.is_empty() {
                    out.push_str(&format!("### {}\n", f.path));
                }
                out.push_str(&format!("{}\n", f.summary));
                if let Some(k) = f.key_code.as_deref().filter(|k| !k.is_empty()) {
                    out.push_str(&format!("{}\n", code_fence(k)));
                }
                out.push('\n');
            }
        }
        list(&mut out, "Errors + Fixes", &self.errors_and_fixes);
        list(&mut out, "Problem Solving", &self.problem_solving);
        list(&mut out, "User Messages", &self.user_messages);
        list(&mut out, "Pending Tasks", &self.pending_tasks);
        if let Some(c) = self.current_work.as_deref().filter(|c| !c.is_empty()) {
            out.push_str(&format!("## Current Work\n{c}\n\n"));
        }
        if let Some(n) = self.next_step.as_deref().filter(|n| !n.is_empty()) {
            out.push_str(&format!("## Next Step\n{n}\n"));
        }
        out.trim().to_owned()
    }
}

fn code_fence(code: &str) -> String {
    let (mut longest, mut run) = (0usize, 0usize);
    for c in code.chars() {
        if c == '`' {
            run += 1;
            longest = longest.max(run);
        } else {
            run = 0;
        }
    }
    let fence = "`".repeat((longest + 1).max(3));
    format!("{fence}\n{}\n{fence}", code.trim_end_matches('\n'))
}

fn leading_object(text: &str) -> Option<&str> {
    let text = text.trim_start();
    if !text.starts_with('{') {
        return None;
    }
    let (mut depth, mut in_string, mut escaped) = (0usize, false, false);
    for (idx, ch) in text.char_indices() {
        if in_string {
            if escaped {
                escaped = false;
            } else if ch == '\\' {
                escaped = true;
            } else if ch == '"' {
                in_string = false;
            }
            continue;
        }
        match ch {
            '"' => in_string = true,
            '{' => depth += 1,
            '}' => {
                depth -= 1;
                if depth == 0 {
                    return Some(&text[..=idx]);
                }
            }
            _ => {}
        }
    }
    None
}

fn json_candidates(text: &str) -> Vec<&str> {
    const TERMINATOR: &str = "</analysis>";
    let cuts: Vec<usize> =
        std::iter::once(0).chain(text.match_indices(TERMINATOR).map(|(i, _)| i + TERMINATOR.len())).collect();
    let mut candidates: Vec<&str> = Vec::new();
    for &cut in cuts.iter().rev() {
        let tail = &text[cut..];
        let later = tail.matches(TERMINATOR).count();
        let fenced: Vec<&str> = tail
            .match_indices("```json")
            .collect::<Vec<_>>()
            .into_iter()
            .rev()
            .filter_map(|(i, m)| leading_object(&tail[i + m.len()..]))
            .collect();
        candidates
            .extend(fenced.into_iter().chain(leading_object(tail)).filter(|c| c.matches(TERMINATOR).count() == later));
    }
    candidates.extend(leading_object(text));
    candidates.dedup();
    candidates
}

/// `summary_message`'s text: the rendered structured summary, or the reply's text as it is.
pub fn summary_text(reply: &str) -> String {
    let parsed = json_candidates(reply).into_iter().find_map(|c| Summary::from_value(safely_parse_json(c).ok()?));
    match parsed.map(|s| s.render()) {
        Some(r) if !r.trim().is_empty() => r,
        _ => reply.to_owned(),
    }
}

/// serde_json's compact text of a value (Goose's `serde_json::to_string`).
pub fn to_text(v: &SValue) -> String {
    serde_json::to_string(v).unwrap_or_else(|_| "{}".into())
}
