//! Bare runner for Mouseion's Codex 0.162.1 rebuild: harness.yaml on Fausth's Rust engine (spec v0.7), Codex's
//! Responses wire (wire.rs) and Codex's request loop around it (host.rs).
//!
//!   codex-rebuild replay <recording.jsonl> [--report FILE] [--log FILE] [--harness FILE] [--auto-compact-limit N]
//!   codex-rebuild live --task <text|@file> --base-url <url> [--model ID] [--key-env NAME] [--effort high]
//!                      [--cwd DIR] [--no-tools] [--log FILE] [--auto-compact-limit N]
//!
//! `--auto-compact-limit N` is config.toml's `model_auto_compact_token_limit`: Codex compacts at
//! min(N, ⌊0.9 × window⌋) (core/src/config: get_auto_compact_token_limit): N joins the compaction hook's `min`, the
//! file's `{window: 0.9}`, as a list of bounds (Fausth 0.7.5), the smaller of which holds.
//!
//! `replay` checks a recording of the original Codex (Mouseion's proxy, or checks/capture.py): the copy gets Codex's
//! recorded answers and tool outputs, and every request it builds is compared with Codex's, JSON first, then byte for
//! byte. Exit 0 when all match. `live` was written but never run (it calls a model); its tools are stubs.

mod host;
mod live;
mod replay;
mod wire;

use fausth::run;
use fausth::value::{parse_json, Map, Value};
use host::CodexHost;
use mouseion_lib::cli::{self, Opt};
use mouseion_lib::live::tool_stub;
use mouseion_lib::harness::{load_with, run_end, when_with_bound};
use mouseion_lib::verdict::{token, wire_coverage, Report};
use wire::{RunValues, Wire};

const HARNESS: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/harness.yaml");

/// The harness with `--auto-compact-limit` applied: the limit joins the compaction hook's `min` (the file's
/// `{window: 0.9}`, the window the host's count gives), and the smaller holds.
fn load_harness(opt: &Opt, values: &Map) -> Result<fausth::Harness, String> {
    let path = cli::harness_path(opt, HARNESS);
    let Some(limit) = opt.get("auto-compact-limit") else { return load_with(path, values, &[]) };
    let limit: u64 = limit.parse().map_err(|_| format!("--auto-compact-limit: not a number: {limit}"))?;
    load_with(path, values, &[("codex-compaction", when_with_bound(path, "codex-compaction", Value::from(limit))?)])
}

/// Host values and the run's own values from Codex's first request.
fn from_first(req: &Value) -> Result<(RunValues, Map, String), String> {
    let get = |v: &Value, path: &[&str]| -> Option<String> {
        let mut cur = v;
        for p in path {
            cur = cur.get(p)?;
        }
        cur.as_str().map(str::to_owned)
    };
    let meta = get(req, &["client_metadata", "x-codex-turn-metadata"])
        .and_then(|t| parse_json(&t).ok())
        .ok_or("the first request has no x-codex-turn-metadata")?;
    let vals = RunValues {
        thread_id: get(req, &["prompt_cache_key"]).ok_or("no prompt_cache_key")?,
        installation_id: meta.get_str("installation_id").unwrap_or("").to_owned(),
        turn_id: meta.get_str("turn_id").unwrap_or("").to_owned(),
        turn_started_at_ms: meta.get("turn_started_at_unix_ms").and_then(Value::as_f64).unwrap_or(0.0),
        analytics_enabled: meta.get("analytics_enabled").and_then(Value::as_bool).unwrap_or(true),
        model: get(req, &["model"]).unwrap_or_default(),
        effort: get(req, &["reasoning", "effort"]),
    };
    let input = req.get("input").and_then(Value::as_array).ok_or("no input")?;
    let parts = |i: usize| -> Vec<String> {
        input
            .get(i)
            .and_then(|m| m.get("content"))
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter_map(|p| p.get_str("text").map(str::to_owned))
            .collect()
    };
    let between = |t: &str, a: &str, b: &str| -> Option<String> {
        let start = t.find(a)? + a.len();
        let end = t[start..].find(b)? + start;
        Some(t[start..end].to_owned())
    };
    let mut values = Map::new();
    let skills = parts(1).into_iter().next().unwrap_or_default();
    values.insert("CODEX_HOME", Value::from(between(&skills, "- `r0` = `", "/skills/.system`").unwrap_or_default()));
    let user_ctx = parts(2);
    let env = user_ctx.iter().find(|p| p.starts_with("<environment_context>")).cloned().unwrap_or_default();
    for (name, tag) in [("CWD", "cwd"), ("SHELL_NAME", "shell"), ("DATE", "current_date"), ("TZ_NAME", "timezone")] {
        let v = between(&env, &format!("<{tag}>"), &format!("</{tag}>")).unwrap_or_default();
        values.insert(name, Value::from(v));
    }
    let agents = user_ctx
        .iter()
        .find(|p| p.starts_with("# AGENTS.md instructions for "))
        .and_then(|p| between(p, "\n\n<INSTRUCTIONS>\n", "\n</INSTRUCTIONS>"))
        .unwrap_or_default();
    values.insert("AGENTS_MD", Value::from(agents));
    let task_index = 3;
    let task = parts(task_index).join("");
    Ok((vals, values, task))
}

fn replay(path: &str, opt: &Opt) -> Result<i32, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    let transport = replay::ReplayTransport::read(&text)?;
    let first = transport.reqs.first().ok_or("no POST /v1/responses requests in the recording")?.body.clone();
    let (vals, values, task) = from_first(&first)?;
    let harness = load_harness(opt, &values)?;
    let mut report = Report::new(vec![
        format!("recording: {path}"),
        format!(
            "requests: {} (responses {}, other {})",
            transport.reqs.len() + transport.other.len(),
            transport.reqs.len(),
            transport.other.len()
        ),
        format!(
            "host values: {}",
            fausth::value::canon(&Value::Object(
                values.iter().filter(|(k, _)| k.as_str() != "AGENTS_MD").map(|(k, v)| (k.clone(), v.clone())).collect()
            ))
        ),
    ]);
    let wire = Wire::new(vals, false);
    let mut host = CodexHost::new(wire, transport, values, task);
    let log = run(&harness, &mut host);
    let reason = run_end(&log);
    let t = &mut host.transport;
    let mut as_far = false;
    match reason.as_str() {
        "stop" => {}
        "harness_end" => t.tally.lines.push("the run ends as Codex's did (harness_end: the turn failed)".into()),
        "host_end" => {
            as_far = true;
            t.tally.lines.push("the copy ends where the recording does (host_end)".into());
        }
        other => t.tally.problem(format!("run stopped ({other})")),
    }
    if t.pos < t.reqs.len() {
        let line = format!("the copy sent {} requests; Codex sent {}", t.pos, t.reqs.len());
        t.tally.problem(line);
    }
    report.lines.append(&mut t.tally.lines);
    report.lines.extend(host.notes.iter().map(|n| format!("note: {n}")));
    report.lines.extend(host.compactions.iter().cloned());
    report.lines.extend(t.other.iter().map(|o| format!("not a model request: {o}")));
    let t = &host.transport;
    report.add(token(t.tally.problems, !as_far, t.tally.same_bytes, t.tally.compared, "requests", ""));
    report.add(wire_coverage(t.tally.problems, t.other.len(), !as_far, "every recorded request is one the copy sent"));
    cli::write_log(opt, &log, "")?;
    report.finish(t.tally.problems == 0 && t.other.is_empty(), opt.get("report"))
}

fn live(opt: &Opt) -> Result<i32, String> {
    let task = cli::task(opt)?;
    let base_url = opt.get("base-url").ok_or("live needs --base-url")?.clone();
    let model = opt.get("model").cloned().unwrap_or_else(|| "kit.glm-5.3-flash".into());
    let key = cli::key(opt, "OPENAI_API_KEY");
    let cwd = opt
        .get("cwd")
        .cloned()
        .unwrap_or_else(|| std::env::current_dir().map(|p| p.display().to_string()).unwrap_or_default());
    let codex_home =
        std::env::var("CODEX_HOME").unwrap_or_else(|_| format!("{}/.codex", std::env::var("HOME").unwrap_or_default()));
    let shell = std::env::var("SHELL").unwrap_or_else(|_| "/bin/bash".into());
    let tz = std::env::var("TZ").ok().filter(|t| !t.is_empty()).unwrap_or_else(|| {
        let l = cli::shell("readlink", &["-f", "/etc/localtime"]);
        l.split("/zoneinfo/").nth(1).map(str::to_owned).unwrap_or_else(|| "Etc/UTC".into())
    });
    let mut values = Map::new();
    values.insert("CWD", Value::from(cwd.clone()));
    values.insert("SHELL_NAME", Value::from(shell.rsplit('/').next().unwrap_or("bash").to_owned()));
    values.insert("DATE", Value::from(cli::shell("date", &["+%F"])));
    values.insert("TZ_NAME", Value::from(tz));
    values.insert("CODEX_HOME", Value::from(codex_home));
    values.insert("AGENTS_MD", Value::from(std::fs::read_to_string(format!("{cwd}/AGENTS.md")).unwrap_or_default()));
    let thread = uuid::Uuid::now_v7().to_string();
    let vals = RunValues {
        thread_id: thread.clone(),
        installation_id: uuid::Uuid::new_v4().to_string(),
        turn_id: uuid::Uuid::now_v7().to_string(),
        turn_started_at_ms: std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_millis() as f64)
            .unwrap_or(0.0),
        analytics_enabled: false,
        model,
        effort: Some(opt.get("effort").cloned().unwrap_or_else(|| "high".into())),
    };
    let harness = load_harness(opt, &values)?;
    let transport = live::LiveTransport {
        base_url,
        key,
        headers: vec![
            ("originator".into(), "codex_exec".into()),
            ("session-id".into(), thread.clone()),
            ("thread-id".into(), thread.clone()),
            ("x-client-request-id".into(), thread),
        ],
    };
    let mut host = CodexHost::new(Wire::new(vals, true), transport, values, task);
    host.tool_stub = Some(tool_stub(opt.contains_key("no-tools")));
    let log = run(&harness, &mut host);
    cli::write_log(opt, &log, "")?;
    cli::live_end(&log)
}

fn main() {
    cli::main(
        "usage: codex-rebuild replay <recording.jsonl> [--report FILE] [--log FILE] | codex-rebuild live --task <text|@file> --base-url <url> [...]",
        replay,
        live,
    )
}
