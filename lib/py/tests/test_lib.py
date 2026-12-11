"""Unit tests of mouseion_lib (run: .venv/bin/python -m unittest discover -s lib/py/tests)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fausth.engine import HostEnd  # noqa: E402
from mouseion_lib import chat, cli, compare, harness, host, live, recording, replay, sse, verdict  # noqa: E402


def chunk(delta=None, finish=None, usage=None, model="m"):
    obj = {"id": "c1", "model": model, "choices": [] if delta is None else [{"index": 0, "delta": delta,
                                                                              **({"finish_reason": finish} if finish else {})}]}
    if usage:
        obj["usage"] = usage
    return "data: " + json.dumps(obj) + "\n\n"


class Recording(unittest.TestCase):
    def test_paths_and_select(self):
        lines = [{"seq": 1, "method": "POST", "path": "/chat/completions", "req_text": "{\"a\":1}", "status": 200},
                 {"seq": 2, "method": "GET", "url_path": "/v1/models", "status": 200},
                 {"seq": 3, "method": "POST", "path": "/x", "answered_by": "proxy", "req_text": "{}", "status": 500}]
        self.assertEqual([recording.url_path(e) for e in lines], ["/v1/chat/completions", "/v1/models", "/x"])
        chats = recording.requests(lines, suffix="/chat/completions")
        self.assertEqual([e["seq"] for e in chats], [1])
        self.assertEqual(chats[0]["body"], {"a": 1})
        self.assertTrue(recording.answered(lines[0]))
        self.assertFalse(recording.answered(lines[2]))
        self.assertEqual(recording.sequence(lines)[1], ("GET", "/v1/models", ""))

    def test_read(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"
            p.write_text('{"seq": 1}\n\n{"seq": 2}\n')
            self.assertEqual(recording.read_lines(p), [{"seq": 1}, {"seq": 2}])


class Compare(unittest.TestCase):
    def test_diff(self):
        d = compare.diff({"a": 1, "b": [1, 2]}, {"a": 1.0, "b": [1], "c": None}, "X")
        self.assertEqual(d, ["$.a: 1 (copy) vs 1.0 (X)", "$.b: length 2 (copy) vs 1 (X)", "$.c: only in X's"])
        self.assertEqual(len(compare.diff(list(range(30)), list(range(1, 31)), "X")), 20)

    def test_str_subclass(self):
        class Marked(str):
            pass
        self.assertEqual(compare.diff(compare.normalise({"a": Marked("x")}), compare.normalise({"a": "x"}), "X"), [])

    def test_tally(self):
        t = compare.Tally("X")
        self.assertTrue(t.compare("r 1", {"a": 1, "b": 2}, '{"a":1,"b":2}', {"b": 2, "a": 1}, '{"a":1,"b":2}'))
        self.assertTrue(t.compare("r 2", {"a": 1}, '{"a":1}', {"a": 1}, '{"a": 1}'))
        self.assertFalse(t.compare("r 3", {"a": 1}, "", {"a": 2}, ""))
        self.assertEqual((t.compared, t.same_bytes, t.problems), (3, 1, 1))
        self.assertEqual(t.lines[0], "r 1: identical, same bytes")
        self.assertTrue(t.lines[1].startswith("r 2: identical JSON (bytes differ at offset 5:"))
        self.assertEqual(t.lines[2:], ["r 3: 1 differences", "  $.a: 1 (copy) vs 2 (X)"])


class Verdict(unittest.TestCase):
    def test_token(self):
        self.assertEqual(verdict.token(0, True, 3, 4), "TOKEN-IDENTICAL (3 of 4 requests also byte-identical)")
        self.assertEqual(verdict.token(0, False, 3, 4, what="chat requests", extra="2 compactions"),
                         "TOKEN-IDENTICAL AS FAR AS RECORDED (3 of 4 chat requests also byte-identical; 2 compactions)")
        self.assertEqual(verdict.token(2, True, 3, 4), "NOT TOKEN-IDENTICAL: 2 problem(s)")

    def test_wire(self):
        a = [("POST", "/v1/x", "1"), ("POST", "/v1/x", "2")]
        self.assertEqual(verdict.wire_sequence(a, a, True, "X"), (True, ["WIRE-IDENTICAL (2 requests)"]))
        ok, lines = verdict.wire_sequence(a[:1], a, False, "X")
        self.assertFalse(ok)
        self.assertEqual(lines[0], "NOT WIRE-IDENTICAL: first difference at request 2 of 2 recorded, 1 from the copy")
        self.assertEqual(verdict.wire_coverage(0, 1, True, "h"), "WIRE: 1 recorded request(s) the copy doesn't send")
        self.assertEqual(verdict.wire_coverage(0, 0, False, "h"), "WIRE-IDENTICAL AS FAR AS RECORDED (h)")


class Stream(unittest.TestCase):
    def test_sse_split(self):
        text = "event: a\r\ndata: {\"x\":1}\r\n\r\n: comment\n\ndata: [DONE]\n\ndata: {\"y\"\ndata: :2}"
        ev = sse.events(text)
        self.assertEqual([(e.name, e.data) for e in ev], [("a", '{"x":1}'), ("", "[DONE]"), ("", '{"y"\n:2}')])
        objs, done = sse.objects(text)
        self.assertEqual((objs, done), ([{"x": 1}, {"y": 2}], True))
        self.assertEqual(sse.events('data: {"s":"a b"}\n\n')[0].data, '{"s":"a b"}')

    def test_chat_stream(self):
        body = (chunk({"role": "assistant", "content": ""}) + chunk({"reasoning": "th"}) + chunk({"reasoning_content": "x", "reasoning": "y"})
                + chunk({"content": "Hi"}) + chunk({"tool_calls": [{"index": 1, "id": "b", "function": {"name": "g", "arguments": ""}}]})
                + chunk({"tool_calls": [{"index": 0, "id": "a", "function": {"name": "f", "arguments": "{\"k\""}}]})
                + chunk({"tool_calls": [{"index": 0, "function": {"arguments": ":1}"}}]}) + chunk({}, "tool_calls")
                + chunk(None, usage={"prompt_tokens": 5}) + "data: [DONE]\n\n")
        r = chat.parse_stream(body)
        self.assertEqual((r.text, r.reasoning, r.reasoning_field, r.finish, r.usage, r.done, r.model),
                         ("Hi", "thx", "reasoning", "tool_calls", {"prompt_tokens": 5}, True, "m"))
        self.assertEqual([(c.id, c.name, c.arguments) for c in r.calls], [("a", "f", '{"k":1}'), ("b", "g", "")])
        r2 = chat.parse_stream(chunk({"reasoning": "a"}), reasoning_fields=("reasoning_content",))
        self.assertEqual(r2.reasoning, "")

    def test_chat_helpers(self):
        p = chat.parse_plain('{"choices":[{"message":{"content":"x"},"finish_reason":"stop"}],"usage":{"a":1}}')
        self.assertEqual((p.message, p.finish, p.usage), ({"content": "x"}, "stop", {"a": 1}))
        body = {"messages": [{"role": "tool", "tool_call_id": "a", "content": "out"}]}
        self.assertEqual(chat.tool_result(body, "a"), "out")
        self.assertIsNone(chat.tool_result(body, "b"))
        self.assertIsNone(chat.tool_result(None, "a"))
        self.assertEqual(chat.tools([{"name": "n", "description": "d", "input": {}}], strict=False),
                         [{"type": "function", "function": {"name": "n", "description": "d", "parameters": {}, "strict": False}}])
        self.assertEqual(chat.dumps({"a": "é", "b": [1]}), '{"a":"é","b":[1]}')
        self.assertEqual(chat.dumps({"a": "é"}, ascii=True, compact=False), '{"a": "\\u00e9"}')


class Replay(unittest.TestCase):
    def test_stream_resends(self):
        lines = [{"seq": 1, "status": 500, "error": "x", "req_text": '{"a":1}'},
                 {"seq": 2, "status": 200, "req_text": '{"a":1}', "resp_text": "R"},
                 {"seq": 3, "status": 200, "req_text": '{"a":2}'}]
        for e in lines:
            e["body"] = json.loads(e["req_text"])
        t = compare.Tally("X")
        s = replay.Stream(lines, t)
        e, attempts = s.send({"a": 1}, '{"a":1}')
        self.assertEqual((e["seq"], attempts, s.resent), (2, ["seq 1: no answer (status 500, x)"], 1))
        self.assertEqual(s.next_body(), {"a": 2})
        self.assertEqual(s.left(), 1)
        s.send({"a": 2}, '{"a":2}')
        with self.assertRaises(HostEnd):
            s.send({"a": 3}, '{"a":3}')
        self.assertEqual(len(s.expected), 3)  # the request past the recording is not one it holds
        self.assertEqual((t.compared, t.same_bytes, t.problems), (3, 3, 0))


class ReplayAnswered(unittest.TestCase):
    def test_own_answered(self):
        lines = [{"seq": 1, "status": 200, "req_text": '{"a":1}', "resp_text": "data: x"},
                 {"seq": 2, "status": 200, "req_text": '{"a":1}', "resp_text": "data: [DONE]"}]
        for e in lines:
            e["body"] = json.loads(e["req_text"])
        s = replay.Stream(lines, compare.Tally("X"), answered=lambda e: "[DONE]" in e["resp_text"])
        e, attempts = s.send({"a": 1}, '{"a":1}')
        self.assertEqual((e["seq"], len(attempts)), (2, 1))


class Harness(unittest.TestCase):
    def test_load_includes(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "part.yaml").write_text("template: Title it.\n")
            (Path(d) / "main.yaml").write_text(
                "spec: harness/0.7.8\nname: main\nprompt: ${CWD} here\nhandlers:\n  x: {description: d}\n"
                "hooks:\n  - {id: h, on: user_prompt, run: x, with: {$include: part.yaml}}\n")
            h = harness.load(Path(d) / "main.yaml", {"CWD": "/app"})
            self.assertEqual(h["prompt"], "/app here")
            self.assertEqual(harness.hook_with(h, "h"), {"template": "Title it."})
            (Path(d) / "self.yaml").write_text("spec: harness/0.7.8\nname: s\nprompt: p\nx: {$include: self.yaml}\n")
            with self.assertRaises(SystemExit):
                harness.load(Path(d) / "self.yaml")

    def test_templates(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "h.yaml").write_text("spec: harness/0.7.8\nname: h\nprompt: \"cwd ${CWD}\"\n")
            self.assertEqual(harness.prompt_template(Path(d) / "h.yaml"), "cwd ${CWD}")
        self.assertEqual(harness.template_values("a /x b\nc\nd /x", "a ${CWD} b\n${LIST}\nd ${CWD}",
                                                 multiline=["LIST"], lazy=True), {"CWD": "/x", "LIST": "c"})
        self.assertIsNone(harness.template_values("a\nb", "${X}"))
        self.assertEqual(harness.template_values("a.b (c)", "a.${X} (c)"), {"X": "b"})
        with self.assertRaisesRegex(ValueError, "differs"):
            harness.template_values("1 2", "${X} ${X}")


class TallyOptions(unittest.TestCase):
    def test_note_extra_strict(self):
        t = compare.Tally("X")
        self.assertTrue(t.compare("r1", {"a": 1}, '{"a":1}', {"a": 1}, '{"a":1}', note=" [HTTP 500]"))
        self.assertFalse(t.compare("r2", {"a": 1}, '{"a":1}', {"a": 1}, '{"a":1}', extra=["header x: 1 (copy) vs 2 (X)"]))
        self.assertTrue(t.compare("r3", {"a": 1}, '{"a": 1}', {"a": 1}, '{"a":1}'))
        self.assertFalse(t.compare("r4", {"a": 1}, '{"a": 1}', {"a": 1}, '{"a":1}', strict=True))
        self.assertEqual(t.lines[0], "r1: identical, same bytes [HTTP 500]")
        self.assertEqual(t.lines[1:3], ["r2: 1 differences", "  header x: 1 (copy) vs 2 (X)"])
        self.assertTrue(t.lines[4].startswith("r4: identical JSON (bytes differ at offset 5"))
        self.assertEqual((t.compared, t.same_bytes, t.problems), (4, 1, 2))


class Summary(unittest.TestCase):
    def test_summary(self):
        self.assertEqual(recording.summary({"seq": 7, "method": "GET", "path": "/models", "status": 404}),
                         "seq 7 GET /v1/models (HTTP 404)")
        self.assertEqual(recording.summary({"seq": 8, "method": "POST", "url_path": "/x"}), "seq 8 POST /x (HTTP )")



class Cli(unittest.TestCase):
    def test_main(self):
        seen = []
        rc = cli.main(["replay", "r.jsonl", "--report", "x", "--window", "5"], None,
                      lambda p, o: seen.append((p, o.report, o.log, o.window)) or 3, lambda o: 4,
                      replay_options=lambda p: p.add_argument("--window", type=int))
        self.assertEqual((rc, seen), (3, [("r.jsonl", "x", None, 5)]))
        rc = cli.main(["live", "--task", "t", "--base-url", "u"], None, lambda p, o: 0,
                      lambda o: seen.append((o.model, o.key_env, o.effort, o.no_tools)) or 5,
                      key_env="K", model="m", effort="high", effort_choices=["high", ""])
        self.assertEqual((rc, seen[-1]), (5, ("m", "K", "high", False)))
        with self.assertRaises(SystemExit):
            cli.main(["live", "--task", "t", "--base-url", "u"], None, lambda p, o: 0, lambda o: 0)  # --model required
        self.assertEqual((cli.model_id("openai/x"), cli.model_id("x/y")), ("x", "x/y"))
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "t").write_text("from a file")
            self.assertEqual((cli.task("@" + d + "/t"), cli.task("plain")), ("from a file", "plain"))


class Live(unittest.TestCase):
    def test_post_retry(self):
        import io
        import urllib.error
        answers = [urllib.error.HTTPError("u", 503, "x", {}, None), urllib.error.URLError("down"),
                   io.BytesIO(b"ok")]
        waits = []

        def opener(req, timeout):
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a
        policy = live.Retry(tries=3, statuses=live.OPENAI_SDK, wait=lambda n: n + 1)
        self.assertEqual(live.post("http://x/", "{}", {}, retry=policy, sleep=waits.append, opener=opener), "ok")
        self.assertEqual(waits, [1, 2])
        answers[:] = [urllib.error.HTTPError("u", 400, "x", {}, None)]
        with self.assertRaisesRegex(Exception, "HTTP 400"):
            live.post("http://x/", "{}", {}, retry=policy, sleep=waits.append, opener=opener)
        answers[:] = [urllib.error.HTTPError("u", 500, "x", {}, None)] * 2
        with self.assertRaisesRegex(HostEnd, "HTTP 500"):
            live.post("http://x/", "{}", {}, retry=live.Retry(tries=2), fail=HostEnd, sleep=waits.append, opener=opener)


class HostBase(unittest.TestCase):
    def test_host(self):
        h = host.Host("task", {"A": "1"})
        self.assertEqual((h.user(), h.user(), h.interrupts(1), h.host_values()), ("task", None, [], {"A": "1"}))


class Calls(unittest.TestCase):
    def test_take_advance(self):
        def call(i, name, args):
            return {"id": i, "function": {"name": name, "arguments": args}}
        cs = replay.Calls()
        cs.reply([call("a", "bash", '{"c":"ls"}'), call("b", "bash", '{"c": "pwd"}'), call("c", "read", "")])
        self.assertEqual(cs.take("bash", {"c": "pwd"})["id"], "b")
        with self.assertRaisesRegex(Exception, "no pending call of read with these arguments"):
            cs.take("read", {})
        self.assertEqual(cs.take("read")["id"], "c")
        cs.reply([call("a", "bash", "{}"), call("b", "edit", "{}"), call("c", "bash", "{}")])
        self.assertEqual([cs.advance("bash")["id"], cs.advance("bash")["id"]], ["a", "c"])
        with self.assertRaisesRegex(Exception, "no pending call of edit$"):
            cs.advance("edit")
        self.assertTrue(replay.same_arguments(" ", {}, empty={}))
        self.assertFalse(replay.same_arguments(" ", {}))
        self.assertTrue(replay.same_arguments('{"b":1,"a":[1]}', {"a": [1], "b": 1}))

    def test_finish(self):
        import argparse
        import contextlib
        rep = verdict.Report("head")
        t = compare.Tally("them", rep.lines)
        t.compare("request 1", {"a": 1}, '{"a":1}', {"a": 1}, '{"a":1}')
        lines = [{"seq": 1, "method": "POST", "url_path": "/v1/x", "req_text": '{"a":1}'}]
        with contextlib.redirect_stdout(io_sink()):
            rc = replay.finish(rep, t, True, [("POST", "/v1/x", '{"a":1}')], lines, "them",
                               argparse.Namespace(log=None, report=None))
        self.assertEqual(rc, 0)
        self.assertEqual(rep.lines[-2:], ["TOKEN-IDENTICAL (1 of 1 requests also byte-identical)",
                                          "WIRE-IDENTICAL (1 requests)"])


class O200k(unittest.TestCase):
    def test_counts(self):
        from mouseion_lib import o200k
        t = o200k.shared()
        if t is None:
            self.skipTest("no lib/data/o200k_base.tiktoken")
        for text, n in [
            ("hello world", 2),
            ("Héllo wörld ſtuff I'LL we'Re  \n\n\t x  ", 18),
            ("12345678 3.14159 0x1F", 13),
            ("  \r\n\r\n  foo/bar\n//", 6),
            ("<|endoftext|> literal", 8),
            ("\u001c\u001d spaces nbsp　ideo", 7),
            ("日本語のテキスト、中文测试 😀👍🏽   abc", 15),
        ]:
            self.assertEqual(t.count(text), n, text)
        g = o200k.shared("gpt-tokenizer")
        self.assertEqual(g.count("H\u00e9llo w\u00f6rld \u017ftuff I'LL we'Re  \n\n\t x  "), 19)
        with self.assertRaisesRegex(ValueError, "endoftext"):
            g.count("<|endoftext|> literal")
        # gpt-tokenizer 3.4.0 (MiniMax Code), checked against its own code
        g3 = o200k.shared("gpt-tokenizer-3")
        for text, n in [("H\u00e9llo w\u00f6rld \u017ftuff I'LL we'Re  \n\n\t x  ", 18), ("\ufeffusing x", 4),
                        ("<|endoftext|> literal", 2), ("a<|endoftext|>b", 9), ("<|endoftext|><|im_end|>abc", 9)]:
            self.assertEqual(g3.count(text), n, text)


class When(unittest.TestCase):
    def test_set_when(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "h.yaml").write_text(
                "spec: harness/0.7.8\nname: h\nprompt: p\nhandlers:\n  x: {description: d}\n"
                "hooks:\n  - {id: c, on: pre_request, run: x, when: {count: tokens, min: {window: 0.9}}}\n")
            h = harness.load(Path(d) / "h.yaml", {}, when={"c": {"count": "tokens", "min": 20000}})
            self.assertEqual(h["hooks"][0]["when"], {"count": "tokens", "min": 20000})
            with self.assertRaisesRegex(SystemExit, "no hook z"):
                harness.load(Path(d) / "h.yaml", {}, when={"z": {"count": "steps", "min": 1}})
            with self.assertRaises(SystemExit):
                harness.load(Path(d) / "h.yaml", {}, when={"c": {"count": "tokens"}})
            # a configured threshold added to the file's bound (Fausth 0.7.5: a list, the smallest holds)
            bounded = harness.when_with_bound(Path(d) / "h.yaml", "c", 20000)
            self.assertEqual(bounded, {"count": "tokens", "min": [20000, {"window": 0.9}]})
            self.assertEqual(harness.load(Path(d) / "h.yaml", {}, when={"c": bounded})["hooks"][0]["when"], bounded)
            with self.assertRaisesRegex(SystemExit, "no hook z"):
                harness.when_with_bound(Path(d) / "h.yaml", "z", 1)


def io_sink():
    import io
    return io.StringIO()


if __name__ == "__main__":
    unittest.main()
