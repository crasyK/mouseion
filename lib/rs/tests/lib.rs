//! Unit tests of mouseion-lib (cargo test -j 4), mirroring lib/py/tests/test_lib.py.

use fausth::value::{parse_json, Value};
use mouseion_lib::{chat, cli, compare::Tally, harness, json, live, recording, replay, sse, verdict};

fn v(t: &str) -> Value {
    parse_json(t).unwrap()
}

#[test]
fn recording_paths() {
    let text = "{\"seq\":1,\"method\":\"POST\",\"path\":\"/chat/completions\",\"req_text\":\"{\\\"a\\\":1}\",\"status\":200}\n\n\
                {\"seq\":2,\"method\":\"GET\",\"url_path\":\"/v1/models\",\"status\":200}\n\
                {\"seq\":3,\"method\":\"POST\",\"path\":\"/x\",\"answered_by\":\"proxy\",\"req_text\":\"{}\",\"status\":500,\"error\":\"e\"}";
    let lines = recording::read(text).unwrap();
    assert_eq!(lines.iter().map(|e| e.path.as_str()).collect::<Vec<_>>(), ["/v1/chat/completions", "/v1/models", "/x"]);
    assert!(lines[0].is("POST", "/v1/chat/completions"));
    assert_eq!(lines[0].body, v("{\"a\":1}"));
    assert!(lines[0].answered());
    assert!(!lines[2].answered());
    assert_eq!(recording::sequence(&lines)[1], ("GET".into(), "/v1/models".into(), String::new()));
    assert_eq!(lines[1].summary(), "seq 2 GET /v1/models (HTTP 200)");
}

#[test]
fn diff_and_tally() {
    let mut d = Vec::new();
    json::diff(&v("{\"a\":1,\"b\":[1,2]}"), &v("{\"a\":2,\"b\":[1],\"c\":null}"), "X", "$", &mut d, 160);
    assert_eq!(d, ["$.a: 1 (copy) vs 2 (X)", "$.b: length 2 (copy) vs 1 (X)", "$.c: only in X's"]);
    let mut t = Tally::new("X");
    assert!(t.compare("r 1", &v("{\"a\":1,\"b\":2}"), "{\"a\":1,\"b\":2}", &v("{\"b\":2,\"a\":1}"), "{\"a\":1,\"b\":2}"));
    assert!(t.compare("r 2", &v("{\"a\":1}"), "{\"a\":1}", &v("{\"a\":1}"), "{\"a\": 1}"));
    assert!(!t.compare("r 3", &v("{\"a\":1}"), "", &v("{\"a\":2}"), ""));
    assert_eq!((t.compared, t.same_bytes, t.problems), (3, 1, 1));
    assert_eq!(t.lines[0], "r 1: identical, same bytes");
    assert!(t.lines[1].starts_with("r 2: identical JSON (bytes differ at offset 5:"));
    assert_eq!(t.lines[2..], ["r 3: 1 differences", "  $.a: 1 (copy) vs 2 (X)"]);
    assert_eq!(json::write(&v("{\"b\":\"é\\n\",\"a\":[1,true,null]}")), "{\"b\":\"é\\n\",\"a\":[1,true,null]}");
}

#[test]
fn verdict_lines() {
    assert_eq!(verdict::token(0, true, 3, 4, "requests", ""), "TOKEN-IDENTICAL (3 of 4 requests also byte-identical)");
    assert_eq!(
        verdict::token(0, false, 3, 4, "chat requests", "2 compactions"),
        "TOKEN-IDENTICAL AS FAR AS RECORDED (3 of 4 chat requests also byte-identical; 2 compactions)"
    );
    assert_eq!(verdict::token(2, true, 3, 4, "requests", ""), "NOT TOKEN-IDENTICAL: 2 problem(s)");
    let a: Vec<(String, String, String)> =
        vec![("POST".into(), "/v1/x".into(), "1".into()), ("POST".into(), "/v1/x".into(), "2".into())];
    assert_eq!(verdict::wire_sequence(&a, &a, true, "X"), (true, vec!["WIRE-IDENTICAL (2 requests)".to_owned()]));
    let (ok, lines) = verdict::wire_sequence(&a[..1], &a, false, "X");
    assert!(!ok);
    assert_eq!(lines[0], "NOT WIRE-IDENTICAL: first difference at request 2 of 2 recorded, 1 from the copy");
    assert_eq!(verdict::wire_coverage(0, 1, true, "h"), "WIRE: 1 recorded request(s) the copy doesn't send");
    assert_eq!(verdict::wire_coverage(0, 0, false, "h"), "WIRE-IDENTICAL AS FAR AS RECORDED (h)");
}

fn chunk(delta: Option<&str>, finish: Option<&str>, usage: Option<&str>) -> String {
    let choices = match delta {
        None => "[]".to_owned(),
        Some(d) => format!(
            "[{{\"index\":0,\"delta\":{d}{}}}]",
            finish.map(|f| format!(",\"finish_reason\":\"{f}\"")).unwrap_or_default()
        ),
    };
    let usage = usage.map(|u| format!(",\"usage\":{u}")).unwrap_or_default();
    format!("data: {{\"id\":\"c1\",\"model\":\"m\",\"choices\":{choices}{usage}}}\n\n")
}

#[test]
fn sse_and_chat() {
    let text = "event: a\r\ndata: {\"x\":1}\r\n\r\n: comment\n\ndata: [DONE]\n\ndata: {\"y\"\ndata: :2}";
    let ev = sse::events(text);
    assert_eq!(
        ev.iter().map(|e| (e.name.as_str(), e.data.as_str())).collect::<Vec<_>>(),
        [("a", "{\"x\":1}"), ("", "[DONE]"), ("", "{\"y\"\n:2}")]
    );
    let (objs, done) = sse::objects(text);
    assert_eq!((objs, done), (vec![v("{\"x\":1}"), v("{\"y\":2}")], true));
    assert_eq!(sse::events("data: {\"s\":\"a\u{2028}b\"}\n\n")[0].data, "{\"s\":\"a\u{2028}b\"}");
    let body = [
        chunk(Some("{\"role\":\"assistant\",\"content\":\"\"}"), None, None),
        chunk(Some("{\"reasoning\":\"th\"}"), None, None),
        chunk(Some("{\"reasoning_content\":\"x\",\"reasoning\":\"y\"}"), None, None),
        chunk(Some("{\"content\":\"Hi\"}"), None, None),
        chunk(Some("{\"tool_calls\":[{\"index\":1,\"id\":\"b\",\"function\":{\"name\":\"g\",\"arguments\":\"\"}}]}"), None, None),
        chunk(Some("{\"tool_calls\":[{\"index\":0,\"id\":\"a\",\"function\":{\"name\":\"f\",\"arguments\":\"{\\\"k\\\"\"}}]}"), None, None),
        chunk(Some("{\"tool_calls\":[{\"index\":0,\"function\":{\"arguments\":\":1}\"}}]}"), None, None),
        chunk(Some("{}"), Some("tool_calls"), None),
        chunk(None, None, Some("{\"prompt_tokens\":5}")),
        "data: [DONE]\n\n".to_owned(),
    ]
    .concat();
    let r = chat::parse_stream(&body, &chat::REASONING_FIELDS);
    assert_eq!((r.text.as_str(), r.reasoning.as_str()), ("Hi", "thx"));
    assert_eq!(r.reasoning_field.as_deref(), Some("reasoning"));
    assert_eq!(r.finish.as_deref(), Some("tool_calls"));
    assert_eq!(r.usage, Some(v("{\"prompt_tokens\":5}")));
    assert!(r.done);
    assert_eq!(
        r.calls.iter().map(|c| (c.id.as_str(), c.name.as_str(), c.arguments.as_str())).collect::<Vec<_>>(),
        [("a", "f", "{\"k\":1}"), ("b", "g", "")]
    );
    assert_eq!(chat::parse_stream(&chunk(Some("{\"reasoning\":\"a\"}"), None, None), &["reasoning_content"]).reasoning, "");
    let req = v("{\"messages\":[{\"role\":\"tool\",\"tool_call_id\":\"a\",\"content\":\"out\"}]}");
    assert_eq!(chat::tool_result(&req, "a"), Some(&v("\"out\"")));
    assert_eq!(chat::tool_result(&req, "b"), None);
}

#[test]
fn flags() {
    let args: Vec<String> = ["replay", "f", "--report", "r", "--x", "--y", "1"].iter().map(|s| s.to_string()).collect();
    let (pos, opt) = cli::flags(&args);
    assert_eq!(pos, ["replay", "f"]);
    assert_eq!((opt["report"].as_str(), opt["x"].as_str(), opt["y"].as_str()), ("r", "", "1"));
}

#[test]
fn harness_includes_and_hook_with() {
    let dir = std::env::temp_dir().join(format!("mouseion-lib-test-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("child.yaml"), "spec: harness/0.7.7\nname: child\nprompt: \"c\"\n").unwrap();
    std::fs::write(
        dir.join("main.yaml"),
        "spec: harness/0.7.7\nname: main\nprompt: \"cwd ${CWD}\"\nhandlers:\n  h: {description: d}\nhooks:\n  - {id: x, on: stop, run: h, with: {harness: {$include: child.yaml}}}\n",
    )
    .unwrap();
    let main = dir.join("main.yaml").display().to_string();
    let doc = mouseion_lib::harness::read(&main).unwrap();
    let w = mouseion_lib::harness::hook_with(&doc, "x").unwrap();
    assert_eq!(w.get("harness").and_then(|h| h.get_str("name")), Some("child"));
    let mut values = fausth::value::Map::new();
    values.insert("CWD", Value::from("/app"));
    let h = mouseion_lib::harness::load(&main, &values).unwrap();
    assert_eq!(h.value().get_str("prompt"), Some("cwd /app"));
    std::fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn harness_templates() {
    use mouseion_lib::harness::{prompt_template, template_values};
    let dir = std::env::temp_dir().join(format!("mouseion-lib-tpl-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("h.yaml"), "spec: harness/0.7.7\nname: h\nprompt: \"cwd ${CWD}\"\n").unwrap();
    assert_eq!(prompt_template(&dir.join("h.yaml").display().to_string()).unwrap(), "cwd ${CWD}");
    std::fs::remove_dir_all(&dir).unwrap();
    let m = template_values("a /x b\nc\nd /x", "a ${CWD} b\n${LIST}\nd ${CWD}", &["LIST"], true).unwrap().unwrap();
    assert_eq!((m.get_str("CWD"), m.get_str("LIST"), m.len()), (Some("/x"), Some("c"), 2));
    assert!(template_values("a\nb", "${X}", &[], false).unwrap().is_none());
    // greedy and lazy as a regular expression: (.*) (.*) on "1 2 3"
    let g = template_values("1 2 3", "${A} ${B}", &[], false).unwrap().unwrap();
    assert_eq!((g.get_str("A"), g.get_str("B")), (Some("1 2"), Some("3")));
    let l = template_values("1 2 3", "${A} ${B}", &[], true).unwrap().unwrap();
    assert_eq!((l.get_str("A"), l.get_str("B")), (Some("1"), Some("2 3")));
    assert!(template_values("1 2", "${X} ${X}", &[], false).unwrap_err().contains("differs"));
}

#[test]
fn tally_options_and_summary() {
    use mouseion_lib::compare::Opt;
    let mut t = Tally::new("X");
    let a = v("{\"a\":1}");
    assert!(t.compare_with("r 1", &a, "{\"a\":1}", &a, "{\"a\":1}", Opt { note: " [HTTP 500]", ..Opt::default() }));
    assert!(!t.compare_with("r 2", &a, "{\"a\":1}", &a, "{\"a\":1}", Opt { extra: vec!["headers: x".into()], ..Opt::default() }));
    assert!(!t.compare_with("r 3", &a, "{\"a\":1}", &a, "{\"a\": 1}", Opt { strict: true, ..Opt::default() }));
    assert_eq!((t.compared, t.same_bytes, t.problems), (3, 1, 2));
    assert_eq!(t.lines[..3], ["r 1: identical, same bytes [HTTP 500]", "r 2: 1 differences", "  headers: x"]);
    assert!(t.lines[3].starts_with("r 3: identical JSON (bytes differ at offset 5:"));
    let lines = recording::read("{\"seq\":7,\"method\":\"GET\",\"path\":\"/models\",\"status\":404}\n{\"seq\":8,\"method\":\"POST\",\"url_path\":\"/x\"}").unwrap();
    assert_eq!(lines[0].summary(), "seq 7 GET /v1/models (HTTP 404)");
    assert_eq!(lines[1].summary(), "seq 8 POST /x (HTTP )");
}

fn line(seq: u32, body: &str, status: u16, extra: &str) -> String {
    let body = body.replace('\\', "\\\\").replace('"', "\\\"");
    format!("{{\"seq\":{seq},\"ts\":{seq}.5,\"method\":\"POST\",\"url_path\":\"/v1/chat/completions\",\"req_text\":\"{body}\",\"status\":{status}{extra}}}")
}

#[test]
fn replay_streams() {
    let text = [
        line(1, "{\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}]}", 200, ",\"req_headers\":{\"X-Role\":\"main\"}"),
        line(2, "{\"title\":1}", 0, ""),
        line(3, "{\"compact\":1}", 200, ""),
        line(4, "{\"messages\":[{\"role\":\"tool\",\"tool_call_id\":\"c1\",\"content\":\"out\"}]}", 500, ""),
    ]
    .join("\n");
    let mut st = replay::Streams::new("X");
    for e in recording::read(&text).unwrap() {
        match e.seq as u32 {
            2 => st.add("title", e, false),
            3 => st.stop("compaction", &e, true),
            _ => st.add("main", e, true),
        }
    }
    assert_eq!((st.left(), st.left_of("main"), st.left_of("x"), st.first_ts), (3, 2, 0, Some(1.5)));
    let r = st.take("main", "main", true).unwrap();
    assert_eq!(replay::header(&r, "x-role"), Some("main"));
    assert_eq!(replay::headers(&r), [("x-role".to_owned(), "main".to_owned())]);
    assert!(st.compare("main", &r, "{\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}]}", "no answer"));
    assert_eq!(st.tally.lines[0], "main (seq 1): identical, same bytes");
    assert_eq!(st.result(|b| chat::tool_result(b, "c1")).as_deref(), Some("out"));
    let t = st.take("title", "title", false).unwrap();
    assert_eq!(replay::status(&t), None);
    st.compare("title", &t, "{\"title\":1}", "no answer");
    assert_eq!(st.tally.lines[1], "title (seq 2) [no answer]: identical, same bytes");
    assert_eq!(st.stop_before("main"), Some((3.0, "compaction".into())));
    assert!(matches!(st.take("title", "title", false), Err(fausth::HostError::End(t)) if t == "the copy sends a title request X didn't send (its run ends here)"));
    let resp = v("{\"input\":[{\"type\":\"function_call_output\",\"call_id\":\"a\",\"output\":{\"x\":1}}]}");
    assert_eq!(replay::function_output(&resp, "a").map(replay::result_text).as_deref(), Some("{\"x\":1}"));
    assert_eq!(harness::with_attempts(v("{\"a\":1}"), &["x".into()]), v("{\"a\":1,\"attempts\":[\"x\"]}"));
    assert_eq!(harness::with_attempts(v("{\"a\":1}"), &[]), v("{\"a\":1}"));
}

#[test]
fn live_exchange() {
    use std::io::{Read, Write};
    let server = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let port = server.local_addr().unwrap().port();
    let t = std::thread::spawn(move || {
        let (mut c, _) = server.accept().unwrap();
        // read until the body (2 bytes) is in: head and body may come in separate reads
        let (mut got, mut buf) = (Vec::new(), vec![0; 4096]);
        while !got.windows(4).any(|w| w == b"\r\n\r\n") || !got.ends_with(b"}") {
            let n = c.read(&mut buf).unwrap();
            if n == 0 {
                break;
            }
            got.extend_from_slice(&buf[..n]);
        }
        c.write_all(b"HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n3\r\nabc\r\n2\r\nde\r\n0\r\n\r\n").unwrap();
        String::from_utf8_lossy(&got).into_owned()
    });
    let url = format!("http://127.0.0.1:{port}/v1/x");
    let a = live::request("POST", &url, &[("authorization", "Bearer k".into()), ("host", String::new())], Some("{}"), None).unwrap();
    assert_eq!((a.status(), a.text.as_str(), a.broken), (Some(200), "abcde", false));
    let head = t.join().unwrap();
    assert_eq!(head, format!("POST /v1/x HTTP/1.1\r\nauthorization: Bearer k\r\nhost: 127.0.0.1:{port}\r\ncontent-length: 2\r\nconnection: close\r\n\r\n{{}}"));
    assert!(live::split("https://x/").is_err());
    assert_eq!(live::split("http://h:1").unwrap(), ("h:1".into(), "/".into()));
    let past = std::time::Instant::now();
    assert_eq!(live::request("POST", &url, &[], Some(""), Some(past)).unwrap().status(), None);
}

#[test]
fn cli_helpers() {
    let mut opt = cli::Opt::new();
    assert!(cli::task(&opt).is_err());
    opt.insert("task".into(), "do it".into());
    assert_eq!(cli::task(&opt).unwrap(), "do it");
    assert_eq!(cli::harness_path(&opt, "own.yaml"), "own.yaml");
    assert_eq!(cli::shell("echo", &[" a "]), "a");
}

#[test]
fn o200k_counts() {
    let Some(t) = mouseion_lib::o200k::shared() else {
        eprintln!("no lib/data/o200k_base.tiktoken: skipped");
        return;
    };
    for (text, n) in [
        ("hello world", 2),
        ("Héllo wörld ſtuff I'LL we'Re  \u{a}\u{a}\u{9} x  ", 18),
        ("12345678 3.14159 0x1F", 13),
        ("  \u{d}\u{a}\u{d}\u{a}  foo/bar\u{a}//", 6),
        ("<|endoftext|> literal", 8),
        ("\u{1c}\u{1d} spaces\u{a0}nbsp\u{3000}ideo", 7),
        ("日本語のテキスト、中文测试 😀👍🏽 \u{2028} abc", 15),
    ] {
        assert_eq!(t.count(text), n, "{text:?}");
    }
    let g = mouseion_lib::o200k::shared_gpt_tokenizer().unwrap();
    assert_eq!(g.try_count("H\u{e9}llo w\u{f6}rld \u{17f}tuff I'LL we'Re  \n\n\t x  "), Ok(19));
    assert!(g.try_count("<|endoftext|> literal").unwrap_err().contains("endoftext"));
    // gpt-tokenizer 3.4.0 (MiniMax Code), checked against its own code
    let g3 = mouseion_lib::o200k::shared_gpt_tokenizer_3().unwrap();
    for (text, n) in [
        ("H\u{e9}llo w\u{f6}rld \u{17f}tuff I'LL we'Re  \n\n\t x  ", 18),
        ("\u{feff}using x", 4),
        ("<|endoftext|> literal", 2),
        ("a<|endoftext|>b", 9),
        ("<|endoftext|><|im_end|>abc", 9),
    ] {
        assert_eq!(g3.count(text), n, "{text:?}");
    }
}

#[test]
fn harness_set_when() {
    let dir = std::env::temp_dir().join(format!("mouseion-lib-when-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(
        dir.join("h.yaml"),
        "spec: harness/0.7.7\nname: h\nprompt: p\nhandlers:\n  x: {description: d}\nhooks:\n  - {id: c, on: pre_request, run: x, when: {count: tokens, min: {window: 0.9}}}\n",
    )
    .unwrap();
    let p = dir.join("h.yaml").display().to_string();
    let m = fausth::value::Map::new();
    let h = harness::load_with(&p, &m, &[("c", v("{\"count\":\"tokens\",\"min\":20000}"))]).unwrap();
    let when = h.value().get("hooks").and_then(|x| x.as_array()).unwrap()[0].get("when").cloned().unwrap();
    assert_eq!(when, v("{\"count\":\"tokens\",\"min\":20000}"));
    assert!(harness::load_with(&p, &m, &[("z", v("{\"count\":\"steps\",\"min\":1}"))]).unwrap_err().contains("no hook z"));
    assert!(harness::load_with(&p, &m, &[("c", v("{\"count\":\"tokens\"}"))]).is_err());
    // a configured threshold added to the file's bound (Fausth 0.7.5: a list, the smallest holds)
    let bounded = harness::when_with_bound(&p, "c", v("20000")).unwrap();
    assert_eq!(bounded, v("{\"count\":\"tokens\",\"min\":[20000,{\"window\":0.9}]}"));
    let h = harness::load_with(&p, &m, &[("c", bounded.clone())]).unwrap();
    assert_eq!(h.value().get("hooks").and_then(|x| x.as_array()).unwrap()[0].get("when").cloned().unwrap(), bounded);
    assert!(harness::when_with_bound(&p, "z", v("1")).unwrap_err().contains("no hook z"));
    std::fs::remove_dir_all(&dir).unwrap();
}
