//! Bare runner for Mouseion's Prime Agent 0.10.5 rebuild: harness.yaml on Fausth's Rust engine (spec v0.7.2), Prime's
//! Chat Completions wire (wire.rs) and Prime's request loop and turn boundary around it (host.rs, boundary.rs).
//!
//!   prime-agent-rebuild replay <recording.jsonl> [--context-window N] [--report FILE] [--log FILE] [--harness FILE]
//!   prime-agent-rebuild live --task <text|@file> --base-url <url> [--model ID] [--key-env NAME] [--effort high]
//!                            [--max-tokens N] [--context-window N] [--cwd DIR] [--install-dir DIR] [--no-tools]
//!                            [--log FILE]
//!
//! `replay` checks a recording of the original Prime Agent (Mouseion's proxy, or checks/capture.py): the copy gets
//! Prime's recorded answers and tool outputs, and every request it builds is compared with Prime's, JSON first, then
//! byte for byte, and its headers as a set. Exit 0 when all match. The context window is not in any request: it is
//! models.json's (200,000 in Mouseion's wrapper, the default here). `live` was written but never run (it calls a
//! model); its tools are stubs.

mod boundary;
mod host;
mod live;
mod partial_json;
mod replay;
mod validation;
mod wire;

use fausth::value::{Map, Value};
use fausth::{run, Harness};
use host::PrimeHost;
use mouseion_lib::cli::{self, Opt};
use mouseion_lib::harness::run_end;
use mouseion_lib::json;
use mouseion_lib::verdict::{token, wire_coverage, Report};
use wire::Config;

const HARNESS: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/harness.yaml");

/// The harness (mouseion-lib's `load`) and python_repl's input schema for Prime's own validator.
fn load(path: &str, values: &Map) -> Result<(Harness, serde_json::Value), String> {
    let h = mouseion_lib::harness::load(path, values)?;
    let filled = h.value();
    let schema = filled
        .get("tools")
        .and_then(|t| t.get("python_repl"))
        .and_then(|t| t.get("input"))
        .map(fausth::value::canon)
        .ok_or("harness.yaml has no python_repl input schema")?;
    // member order matters to Prime's validator (it walks `properties` in order): read it back in the file's order
    let schema = serde_json::from_str(&json::write(
        filled.get("tools").and_then(|t| t.get("python_repl")).and_then(|t| t.get("input")).unwrap(),
    ))
    .or_else(|_| serde_json::from_str(&schema))
    .map_err(|e| e.to_string())?;
    Ok((h, schema))
}

fn between(t: &str, a: &str, b: &str) -> Option<String> {
    let start = t.find(a)? + a.len();
    let end = t[start..].find(b)? + start;
    Some(t[start..end].to_owned())
}

/// Host values, the run's config and the task from Prime's first request.
fn from_first(req: &Value, window: u64) -> Result<(Config, Map, String), String> {
    let messages = req.get("messages").and_then(Value::as_array).ok_or("no messages")?;
    let system = messages.first().and_then(|m| m.get_str("content")).ok_or("no developer message")?;
    let mut values = Map::new();
    let install = between(system, "<location>", "/skills/").ok_or("no skill location in the prompt")?;
    values.insert("INSTALL_DIR", Value::from(install));
    values.insert("UTC_DATE", Value::from(between(system, "\nCurrent date: ", "\n").unwrap_or_default()));
    values.insert("CWD", Value::from(between(system, "\nWorking directory: ", "\n").unwrap_or_default()));
    let log = between(system, "\nConversation log: ", "\n").unwrap_or_default();
    let (dir, file) = log.rsplit_once('/').unwrap_or(("", &log));
    values.insert("SESSION_DIR", Value::from(dir.to_owned()));
    values.insert("SESSION_ID", Value::from(file.strip_suffix(".jsonl").unwrap_or(file).to_owned()));
    let context = if system.contains("\n\n# Project Context\n\nProject-specific instructions and guidelines:\n\n") {
        between(
            system,
            "\n\n# Project Context\n\nProject-specific instructions and guidelines:\n\n",
            "\n\nThe following skills provide",
        )
        .unwrap_or_default()
    } else {
        String::new()
    };
    values.insert("CONTEXT_FILES", Value::from(context));
    // the task: the user message after the harness digest
    let task = messages
        .get(2)
        .and_then(|m| m.get("content"))
        .and_then(Value::as_array)
        .map(|p| p.iter().filter_map(|x| x.get_str("text")).collect::<Vec<_>>().join(""))
        .ok_or("no task message")?;
    let cfg = Config {
        model: req.get_str("model").unwrap_or_default().to_owned(),
        max_tokens: req.get("max_completion_tokens").and_then(Value::as_f64).unwrap_or(16384.0) as u64,
        context_window: window,
        effort: req.get_str("reasoning_effort").map(str::to_owned),
    };
    Ok((cfg, values, task))
}

fn replay(path: &str, opt: &Opt) -> Result<i32, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    let transport = replay::ReplayTransport::read(&text)?;
    let first = transport.first_turn().ok_or("no POST /v1/chat/completions turn request in the recording")?.req.clone();
    let window = opt.get("context-window").and_then(|w| w.parse().ok()).unwrap_or(200_000);
    let (cfg, values, task) = from_first(&first, window)?;
    let (harness, schema) = load(cli::harness_path(opt, HARNESS), &values)?;
    let mut report = Report::new(vec![
        format!("recording: {path}"),
        format!(
            "requests: {} (chat completions {}, other {})",
            transport.reqs.len() + transport.other.len(),
            transport.reqs.len(),
            transport.other.len()
        ),
        format!(
            "host values: {}",
            fausth::value::canon(&Value::Object(
                values.iter().filter(|(k, _)| k.as_str() != "CONTEXT_FILES").map(|(k, v)| (k.clone(), v.clone())).collect()
            ))
        ),
    ]);
    if values.get_str("SESSION_ID") != Some(transport.session_id.as_str()) {
        report.add(format!(
            "note: the prompt's session id {:?} differs from the x-pi-session-id header {:?}",
            values.get_str("SESSION_ID"),
            transport.session_id
        ));
    }
    let mut host = PrimeHost::new(cfg, transport, values, task, schema);
    let log = run(&harness, &mut host);
    let reason = run_end(&log);
    let t = &mut host.transport;
    let mut as_far = false;
    match reason.as_str() {
        "stop" => {}
        "harness_end" => t.tally.lines.push("the run ends as Prime's did (harness_end: a reply failed)".into()),
        "host_end" => {
            as_far = true;
            t.tally.lines.push("the copy ends where the recording does (host_end)".into());
        }
        other => t.tally.problem(format!("run stopped ({other})")),
    }
    let left: Vec<String> = t.unused().iter().map(|r| format!("seq {} {}", r.seq, r.kind.label())).collect();
    if !left.is_empty() {
        let line = format!("the copy sent {} requests; Prime sent {} more: {}", t.sent, left.len(), left.join(", "));
        t.tally.problem(line);
    }
    report.lines.append(&mut t.tally.lines);
    let t = &host.transport;
    if t.out_of_order > 0 {
        report.add(format!("note: {} request(s) matched out of recorded order (the summary race)", t.out_of_order));
    }
    report.lines.extend(host.notes.iter().map(|n| format!("note: {n}")));
    report.lines.extend(t.other.iter().map(|o| format!("not a model request: {o}")));
    let problems = t.tally.problems;
    report.add(token(problems, !as_far, t.tally.same_bytes, t.tally.compared, "requests", ""));
    report.add(wire_coverage(problems, t.other.len(), !as_far, "every recorded request is one the copy sent, headers as a set"));
    cli::write_log(opt, &log, "")?;
    report.finish(problems == 0 && t.other.is_empty(), opt.get("report"))
}

fn live(opt: &Opt) -> Result<i32, String> {
    let task = cli::task(opt)?;
    let base_url = opt.get("base-url").ok_or("live needs --base-url")?.clone();
    let key = cli::key(opt, "MOUSEION_PROXY_KEY");
    let cwd = opt
        .get("cwd")
        .cloned()
        .unwrap_or_else(|| std::env::current_dir().map(|p| p.display().to_string()).unwrap_or_default());
    let home = std::env::var("HOME").unwrap_or_default();
    let session_id = uuid::Uuid::now_v7().to_string();
    let mut values = Map::new();
    values.insert("INSTALL_DIR", Value::from(opt.get("install-dir").cloned().unwrap_or_else(|| "/opt/prime-agent".into())));
    values.insert("UTC_DATE", Value::from(cli::shell("date", &["-u", "+%F"])));
    values.insert("CWD", Value::from(cwd.clone()));
    values.insert("SESSION_DIR", Value::from(format!("{home}/.prime/agent/sessions")));
    values.insert("SESSION_ID", Value::from(session_id.clone()));
    let agents = std::fs::read_to_string(format!("{cwd}/AGENTS.md")).ok();
    values.insert(
        "CONTEXT_FILES",
        Value::from(agents.map(|a| format!("## {cwd}/AGENTS.md\n\n{a}")).unwrap_or_default()),
    );
    let (harness, schema) = load(cli::harness_path(opt, HARNESS), &values)?;
    let cfg = Config {
        model: opt.get("model").cloned().unwrap_or_else(|| "kit.glm-5.3-flash".into()),
        max_tokens: opt.get("max-tokens").and_then(|m| m.parse().ok()).unwrap_or(16384),
        context_window: opt.get("context-window").and_then(|m| m.parse().ok()).unwrap_or(200_000),
        effort: Some(opt.get("effort").cloned().unwrap_or_else(|| "high".into())).filter(|e| e != "off"),
    };
    let transport = live::LiveTransport { base_url, key, session_id };
    let mut host = PrimeHost::new(cfg, transport, values, task, schema);
    host.tool_stub = Some(mouseion_lib::live::tool_stub(opt.contains_key("no-tools")));
    let log = run(&harness, &mut host);
    cli::write_log(opt, &log, "")?;
    cli::live_end(&log)
}

fn main() {
    cli::main(
        "usage: prime-agent-rebuild replay <recording.jsonl> [--report FILE] [--log FILE] | prime-agent-rebuild live --task <text|@file> --base-url <url> [...]",
        replay,
        live,
    )
}
