"""The harness on the command-line host, as run.py wires it: the deployment's bindings find this folder's
chess_tools.py, its endpoint comes from the environment, and a run plays a move (Fausth's chess tests in
engines/py/tests/test_host.py up to 0.7.7, plus the runner's own command line against a local endpoint)."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ENTRY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENTRY))
import chess  # noqa: E402
import chess_tools  # noqa: E402
import run as runner  # noqa: E402
from fausth.engine import run  # noqa: E402
from fausth.host import DeploymentError, ToolError, load_deployment  # noqa: E402

ENV = {"CHESS_BASE_URL": "http://127.0.0.1:9", "CHESS_API_KEY": "x"}
START_HASH = chess_tools.position_hash(chess.Board())


def reply(message):
    return {"choices": [{"message": {"role": "assistant", **message}, "finish_reason": "stop"}]}


def call(name, args, n):
    return reply({"content": None, "tool_calls": [{"id": f"c{n}", "type": "function",
                                                    "function": {"name": name, "arguments": json.dumps(args)}}]})


SCRIPT = [
    call("board_observe", {}, 1),
    call("board_legal_moves", {}, 2),
    call("board_move", {"move": "d2d4", "position_hash": START_HASH, "reason": "center"}, 3),
    reply({"content": "Played d4."}),
]


class Runner(unittest.TestCase):
    def setUp(self):
        self.harness = runner.harness()

    def test_the_deployment_names_no_endpoint_and_needs_one_from_the_environment(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(DeploymentError, "CHESS_BASE_URL is not set"):
                runner.deployment(runner.DEPLOYMENT, self.harness)
        with mock.patch.dict(os.environ, ENV, clear=True):
            model = runner.deployment(runner.DEPLOYMENT, self.harness)["model"]
        self.assertEqual(model, {"base_url": "http://127.0.0.1:9", "api_key_env": "CHESS_API_KEY",
                                 "model": "kit.glm-5.3-flash", "provider": "kit", "extra": {"reasoning_effort": "low"}})

    def test_a_deployment_that_leaves_an_id_unbound_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "d.yaml"
            d.write_text("model: { base_url: 'http://127.0.0.1:9', api_key_env: TEST_KEY, model: m }\n"
                         "bindings:\n  board_observe: { script: 'chess_tools:board_observe' }\n")
            with self.assertRaisesRegex(DeploymentError, "unbound: board_legal_moves, board_move"):
                load_deployment(d, self.harness)

    def test_chess_tools_report_failures_the_model_should_see(self):
        state = {}
        h = chess_tools.board_observe({}, state)["position_hash"]
        with self.assertRaisesRegex(ToolError, "stale"):
            chess_tools.board_move({"move": "e2e4", "position_hash": "0", "reason": "r"}, state)
        with self.assertRaisesRegex(ToolError, "illegal"):
            chess_tools.board_move({"move": "e2e5", "position_hash": h, "reason": "r"}, state)
        with self.assertRaisesRegex(ToolError, "not a UCI move"):
            chess_tools.board_move({"move": "e4", "position_hash": h, "reason": "r"}, state)
        self.assertEqual(chess_tools.board_move({"move": "e2e4", "position_hash": h, "reason": "r"}, state)["san"], "e4")
        self.assertEqual(chess_tools.board_observe({}, state)["side_to_move"], "black")

    def test_timeout_ms_ends_the_run_with_host_end(self):
        with mock.patch.dict(os.environ, ENV):
            d = runner.deployment(runner.DEPLOYMENT, self.harness)
            host = runner.CliHost(d, ENTRY, iter(["Play."]), timeout_ms=0, verbose=False)
        self.assertEqual(run(self.harness, host).entries[-1]["reason"], "host_end")

    def test_the_harness_runs_on_the_cli_host_with_a_scripted_model(self):
        with mock.patch.dict(os.environ, ENV):
            d = runner.deployment(runner.DEPLOYMENT, self.harness)
            host = runner.host(d, runner.DEPLOYMENT, self.harness, iter(["Play."]), verbose=False)
        replies = iter([
            {"tool_calls": [{"tool": "board_observe", "args": {}}]},
            {"tool_calls": [{"tool": "board_legal_moves", "args": {}}]},
            {"tool_calls": [{"tool": "board_move", "args": {"move": "d2d4", "position_hash": START_HASH, "reason": "center"}}]},
            {"text": "Played d4."},
        ])
        host.transport = lambda request: next(replies)
        log = run(self.harness, host)
        self.assertEqual(log.entries[-1], {"seq": len(log.entries), "type": "run_end", "reason": "stop"})
        self.assertEqual(host.state["board"].peek().uci(), "d2d4")

    def test_the_legal_moves_first_hook_denies_a_move_before_the_list(self):
        with mock.patch.dict(os.environ, ENV):
            d = runner.deployment(runner.DEPLOYMENT, self.harness)
            host = runner.host(d, runner.DEPLOYMENT, self.harness, iter(["Play."]), verbose=False)
        replies = iter([
            {"tool_calls": [{"tool": "board_observe", "args": {}}]},
            {"tool_calls": [{"tool": "board_move", "args": {"move": "d2d4", "position_hash": START_HASH, "reason": "r"}}]},
            {"text": "Stopped."},
        ])
        host.transport = lambda request: next(replies)
        log = run(self.harness, host)
        hooks = [e for e in log.entries if e["type"] == "hook" and e["hook"] == "legal-moves-first"]
        self.assertEqual([e["decision"] for e in hooks], ["deny"])
        self.assertEqual(host.state["board"].fen(), chess.Board().fen())

    def test_run_py_live_plays_against_a_local_endpoint(self):
        seen, script = [], iter(SCRIPT)

        class Endpoint(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                body = json.dumps(next(script)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                env = {**os.environ, "CHESS_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1", "CHESS_API_KEY": "x",
                       "CHESS_MODEL": "m"}
                done = subprocess.run([sys.executable, str(ENTRY / "run.py"), "live", "--user", "Play the best move for White.",
                                       "--log", f"{tmp}/log.jsonl", "--quiet"], env=env, cwd=tmp,
                                      capture_output=True, text=True, timeout=60)
                log = [json.loads(line) for line in Path(f"{tmp}/log.jsonl").read_text().splitlines()]
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("run_end: stop after 4 model responses; position: rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b",
                      done.stderr)
        self.assertEqual(len(seen), 4)
        self.assertEqual(seen[0]["model"], "m")
        self.assertEqual(seen[0]["reasoning_effort"], "low")
        self.assertEqual([t["function"]["name"] for t in seen[0]["tools"]], ["board_observe", "board_legal_moves", "board_move"])
        moved = [e for e in log if e["type"] == "tool_result" and e["tool"] == "board_move"]
        self.assertEqual(len(moved), 1)
        self.assertTrue(moved[0]["ok"])


if __name__ == "__main__":
    unittest.main()
