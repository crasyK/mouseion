//! The runner's command line: `--name value` options and positional words; `--name` before another option or at the
//! end is a switch ("").

use std::collections::HashMap;

pub fn flags(args: &[String]) -> (Vec<String>, HashMap<String, String>) {
    let mut pos = Vec::new();
    let mut opt = HashMap::new();
    let mut i = 0;
    while i < args.len() {
        let a = &args[i];
        if let Some(name) = a.strip_prefix("--") {
            if i + 1 < args.len() && !args[i + 1].starts_with("--") {
                opt.insert(name.to_owned(), args[i + 1].clone());
                i += 1;
            } else {
                opt.insert(name.to_owned(), String::new());
            }
        } else {
            pos.push(a.clone());
        }
        i += 1;
    }
    (pos, opt)
}

/// Options as `flags` gives them.
pub type Opt = HashMap<String, String>;

/// The runner's `main`: `<bin> replay <recording.jsonl> [options]` or `<bin> live [options]`, the mode's exit code,
/// or `usage` (or the mode's error) on stderr and exit 2. The twin of Python's `cli.main`.
pub fn main(
    usage: &str,
    replay: impl FnOnce(&str, &Opt) -> Result<i32, String>,
    live: impl FnOnce(&Opt) -> Result<i32, String>,
) -> ! {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (pos, opt) = flags(&args);
    let result = match (pos.first().map(String::as_str), pos.get(1)) {
        (Some("replay"), Some(file)) => replay(file, &opt),
        (Some("live"), _) => live(&opt),
        _ => Err(usage.into()),
    };
    match result {
        Ok(code) => std::process::exit(code),
        Err(e) => {
            eprintln!("{e}");
            std::process::exit(2);
        }
    }
}

/// `--task`: the text, or a file's text when it starts with `@`; required.
pub fn task(opt: &Opt) -> Result<String, String> {
    match opt.get("task") {
        Some(t) if t.starts_with('@') => std::fs::read_to_string(&t[1..]).map_err(|e| e.to_string()),
        Some(t) => Ok(t.clone()),
        None => Err("live needs --task".into()),
    }
}

/// The key from the environment variable `--key-env` names (or `default`); empty when unset.
pub fn key(opt: &Opt, default: &str) -> String {
    std::env::var(opt.get("key-env").map(String::as_str).unwrap_or(default)).unwrap_or_default()
}

/// `--harness` or the entry's own file.
pub fn harness_path<'a>(opt: &'a Opt, own: &'a str) -> &'a str {
    opt.get("harness").map(String::as_str).unwrap_or(own)
}

/// The run's log (and `more`, launched runs' logs) to `--log`, when given.
pub fn write_log(opt: &Opt, log: &fausth::Log, more: &str) -> Result<(), String> {
    match opt.get("log") {
        Some(f) => std::fs::write(f, log.text() + more).map_err(|e| e.to_string()),
        None => Ok(()),
    }
}

/// A command's standard output, trimmed ("" when it can't run): live host values (date, git, uname).
pub fn shell(cmd: &str, args: &[&str]) -> String {
    std::process::Command::new(cmd)
        .args(args)
        .output()
        .ok()
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_owned())
        .unwrap_or_default()
}

/// The live run's end: the last assistant text printed, exit 0.
pub fn live_end(log: &fausth::Log) -> Result<i32, String> {
    let last = log.entries.iter().rev().find(|e| e.get_str("type") == Some("assistant"));
    println!("{}", last.and_then(|e| e.get_str("text")).unwrap_or(""));
    Ok(0)
}
