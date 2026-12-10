//! Bare runner for Mouseion's Goose 1.61.1 rebuild: harness.yaml on Fausth's Rust engine (spec v0.7.2), Goose's Chat
//! Completions wire (wire.rs), Goose's request loop around it (host.rs) and its own logic (goose.rs).
//!
//!   goose-rebuild replay <recording.jsonl> [--report FILE] [--log FILE] [--harness FILE]
//!   goose-rebuild live --task <text|@file> --base-url <url> [--model ID] [--key-env NAME] [--cwd DIR]
//!                      [--no-tools] [--log FILE]
//!
//! `replay` checks a recording of the original Goose (Mouseion's proxy, or checks/capture.py): the copy gets Goose's
//! recorded answers and tool results, and every request it builds is compared with Goose's, JSON first, then byte
//! for byte. Exit 0 when all match. `live` was written but never run (it calls a model); its tools are stubs.

mod goose;
mod host;
mod live;
mod replay;
mod wire;

use fausth::run;
use fausth::value::{Map, Value};
use host::GooseHost;
use mouseion_lib::cli::{self, Opt};
use mouseion_lib::harness::{load, read, run_end};
use mouseion_lib::verdict::{token, Report};
use wire::{RunValues, Wire};

const HARNESS: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/harness.yaml");

fn between(t: &str, a: &str, b: &str) -> Option<String> {
    let start = t.find(a)? + a.len();
    let end = t[start..].find(b)? + start;
    Some(t[start..end].to_owned())
}

/// The run's values from Goose's first main request: the task, the turn context's time and folder, the project
/// hints after the prompt; and the request's own values (model, max_tokens, the provider's request_params).
fn from_first(req: &Value, base_prompt: &str) -> Result<(RunValues, Map, String), String> {
    let msgs = req.get("messages").and_then(Value::as_array).ok_or("the first request has no messages")?;
    let system = msgs.first().and_then(|m| m.get_str("content")).unwrap_or("");
    let hints = system.strip_prefix(base_prompt).ok_or("the system prompt doesn't start with the harness's prompt")?;
    let first = msgs.get(1).and_then(|m| m.get_str("content")).ok_or("no first user message")?;
    let at = first.rfind("\n<turn-context>\n").ok_or("no <turn-context> in the first user message")?;
    let task = first[..at].to_owned();
    let block = &first[at + 1..];
    let mut values = Map::new();
    values.insert("GOOSE_HINTS", Value::from(hints));
    values.insert("GOOSE_TIME", Value::from(between(block, "<current-time>", "</current-time>").ok_or("no time")?));
    values
        .insert("CWD", Value::from(between(block, "<working-directory>", "</working-directory>").ok_or("no folder")?));
    values.insert("GOOSE_NOTES", Value::from(""));
    values.insert("GOOSE_NO_NOTES", Value::from("1"));
    values.insert("GOOSE_BUDGET", Value::from(""));
    let obj = req.as_object().ok_or("the first request isn't an object")?;
    let keys: Vec<&String> = obj.keys().collect();
    let after = keys.iter().position(|k| *k == "stream_options").map(|i| i + 1).unwrap_or(keys.len());
    let vals = RunValues {
        model: req.get_str("model").unwrap_or("").to_owned(),
        max_tokens: req.get("max_tokens").and_then(Value::as_f64),
        request_params: keys[after..]
            .iter()
            .map(|k| ((*k).clone(), obj.get(k).cloned().unwrap_or(Value::Null)))
            .collect(),
    };
    Ok((vals, values, task))
}

fn base_prompt(raw: &Value) -> Result<String, String> {
    let p = raw.get_str("prompt").ok_or("the harness has no prompt")?;
    Ok(p.strip_suffix("${GOOSE_HINTS}").ok_or("the prompt doesn't end with ${GOOSE_HINTS}")?.to_owned())
}

fn replay(path: &str, opt: &Opt) -> Result<i32, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    let harness_path = cli::harness_path(opt, HARNESS);
    let raw = read(harness_path)?;
    let transport = replay::ReplayTransport::read(&text)?;
    let first = transport.first().ok_or("no main request in the recording")?;
    let (vals, values, task) = from_first(&first, &base_prompt(&raw)?)?;
    let harness = load(harness_path, &values)?;
    let mut report = Report::new(vec![
        format!("recording: {path}"),
        format!(
            "requests: {} (probe {}, chat {} of which compaction {}, other {})",
            transport.probes.len() + transport.posts + transport.st.other.len(),
            transport.probes.len(),
            transport.posts,
            transport.compactions,
            transport.st.other.len()
        ),
        format!(
            "host values: CWD={} GOOSE_TIME={} hints {} chars; request_params {}",
            values.get_str("CWD").unwrap_or(""),
            values.get_str("GOOSE_TIME").unwrap_or(""),
            values.get_str("GOOSE_HINTS").unwrap_or("").chars().count(),
            vals.request_params
                .iter()
                .map(|(k, v)| format!("{k}={}", fausth::value::canon(v)))
                .collect::<Vec<_>>()
                .join(",")
        ),
    ]);
    // Goose probes `GET /v1/models` once at start when the provider declares no context limit (as shipped)
    let probe_ok = transport.probes.len() == 1;
    report.add(match transport.probes.len() {
        1 => "probe: GET /v1/models before the first request, as Goose sends it".into(),
        n => format!("probe: {n} GET /v1/models before the first request (the copy sends one)"),
    });
    let mut host = GooseHost::new(Wire::new(vals), transport, values, task);
    let log = run(&harness, &mut host);
    let reason = run_end(&log);
    let t = &mut host.transport.st;
    let mut as_far = false;
    match reason.as_str() {
        "stop" => {}
        "harness_end" => {
            t.tally.lines.push("the run ends as Goose's did (harness_end: Goose gave up on a request)".into())
        }
        "host_end" => {
            as_far = true;
            let why = log
                .entries
                .iter()
                .rev()
                .find(|e| e.get_str("type") == Some("run_end"))
                .and_then(|e| e.get_str("message").or_else(|| e.get_str("detail")))
                .unwrap_or("")
                .to_owned();
            t.tally.lines.push(format!(
                "the copy ends where the recording does (host_end){}",
                if why.is_empty() { String::new() } else { format!(": {why}") }
            ));
        }
        other => t.tally.problem(format!("run stopped ({other})")),
    }
    if !as_far && t.left() > 0 {
        let line = format!("Goose sent {} request(s) the copy didn't", t.left());
        t.tally.problem(line);
    }
    report.lines.append(&mut t.tally.lines);
    report.lines.extend(host.notes_log.iter().map(|n| format!("note: {n}")));
    if host.compactions > 0 {
        report.add(format!("note: {} compaction(s) built", host.compactions));
    }
    let t = &host.transport.st;
    report.lines.extend(t.other.iter().map(|o| format!("not a model request: {o}")));
    let problems = t.tally.problems;
    report.add(token(problems, !as_far, t.tally.same_bytes, t.tally.compared, "requests", ""));
    // the wire line is Goose's own: the probe, and every request byte for byte
    let far = if as_far { " AS FAR AS RECORDED" } else { "" };
    let wire_ok = problems == 0 && t.other.is_empty() && probe_ok && t.tally.same_bytes == t.tally.compared;
    report.add(if wire_ok {
        format!("WIRE-IDENTICAL{far} (every recorded request is one the copy sent, byte for byte; the probe as Goose sends it)")
    } else if problems > 0 {
        "NOT WIRE-IDENTICAL: the requests differ".into()
    } else if !t.other.is_empty() {
        format!("NOT WIRE-IDENTICAL: {} recorded request(s) the copy doesn't send", t.other.len())
    } else if !probe_ok {
        "NOT WIRE-IDENTICAL: Goose's /v1/models probe is missing or repeated".into()
    } else {
        "NOT WIRE-IDENTICAL: a request is identical only as JSON".into()
    });
    cli::write_log(opt, &log, "")?;
    report.finish(wire_ok, opt.get("report"))
}

fn live(opt: &Opt) -> Result<i32, String> {
    let task = cli::task(opt)?;
    let base_url = opt.get("base-url").ok_or("live needs --base-url")?.clone();
    let model = opt.get("model").cloned().unwrap_or_else(|| "kit.glm-5.3-flash".into());
    let key = cli::key(opt, "KIT_API_KEY");
    let cwd = opt
        .get("cwd")
        .cloned()
        .unwrap_or_else(|| std::env::current_dir().map(|p| p.display().to_string()).unwrap_or_default());
    let now = |fmt: &str| cli::shell("date", &[fmt]);
    let harness_path = cli::harness_path(opt, HARNESS);
    let mut values = Map::new();
    values.insert("GOOSE_HINTS", Value::from(live::hints(&cwd)));
    values.insert("GOOSE_TIME", Value::from(now("+%Y-%m-%d %H:%M:00 %:z")));
    values.insert("CWD", Value::from(live::xml_escape(&cwd)));
    values.insert("GOOSE_NOTES", Value::from(""));
    values.insert("GOOSE_NO_NOTES", Value::from("1"));
    values.insert("GOOSE_BUDGET", Value::from(""));
    let harness = load(harness_path, &values)?;
    let vals = RunValues {
        model: model.clone(),
        max_tokens: Some(131_072.0),
        request_params: vec![("reasoning_effort".into(), Value::from("high"))],
    };
    let transport = live::LiveTransport { base_url, key, session_id: format!("{}_1", now("+%Y%m%d")) };
    transport.probe();
    let mut host = GooseHost::new(Wire::new(vals), transport, values, task);
    host.tool_stub = Some(mouseion_lib::live::tool_stub(opt.contains_key("no-tools")));
    let log = run(&harness, &mut host);
    cli::write_log(opt, &log, "")?;
    cli::live_end(&log)
}

fn main() {
    cli::main(
        "usage: goose-rebuild replay <recording.jsonl> [--report FILE] [--log FILE] | goose-rebuild live --task <text|@file> --base-url <url> [...]",
        replay,
        live,
    )
}
