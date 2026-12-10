#!/usr/bin/env python3
"""The rebuild against the Harness Leaderboard's own fx 0.0.16 trial: the copy's requests, built from fx's own session
log of that trial (replies, reasoning, argument texts, tool results), must have the byte sizes the board's meter logged.

    .venv/bin/python -I harnesses/fx/0.0.16/checks/board_check.py <trial folder>

<trial folder>: data/board-samples/trials/runs/20261108-063145-glm-5-3-flash-full-low-74a5/terminal-bench-2.1/
regex-log__DPDvgA4 (git-ignored; raw board data is never republished: this prints sizes only). The board ran fx with
its own provider `hlb` and model `zai-org/GLM-5.3-Flash:zai-org`, behind a local meter; the session log is fx's record
of every message (research/fx-versions/README.md). Exit 0 when all sizes match.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ENTRY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENTRY))

from fausth.engine import run  # noqa: E402

import run as runner  # noqa: E402
import wire  # noqa: E402


def main() -> int:
    trial = Path(sys.argv[1])
    sessions = list((trial / "agent" / "fx-sessions" / "v2").glob("*/log.jsonl"))
    if len(sessions) != 1:
        raise SystemExit("expected one fx session in the trial")
    log = [json.loads(l) for l in sessions[0].read_text().splitlines() if l.strip()]
    blobs = sessions[0].parent / "blobs"
    items = [r for r in log if r.get("kind") == "item"]
    prefs = next(r["value"] for r in log if r.get("kind") == "set" and r.get("key") == "prefs")
    task = next(r["data"]["text"] for r in items if r["type"] == "user")
    turn = next(r["data"]["messages"][0] for r in items if r["type"] == "runtime_context")
    values = runner.values_from_turn_context(turn + "\n")
    assistants = [r["data"] for r in items if r["type"] == "assistant"]
    calls = [r["data"] for r in items if r["type"] == "tool_call"]
    results = {r["data"]["call_id"]: (blobs / r["data"]["artifact_ref"][len("result-"):-len(".txt")]).read_text()
               for r in items if r["type"] == "tool_result"}

    def parts(a: dict[str, Any]) -> dict[str, Any]:
        return json.loads(a["provider_replay"]["parts_json"]) if a.get("provider_replay") else {}

    # One reply per model request: a step's text and provider state are in its `assistant` item (fx writes one only
    # when the reply had text or state), its calls in `tool_call` items; the last reply has no calls.
    replies = []
    for c in calls:
        a = next((a for a in assistants if c["call_id"] in parts(a).get("_tool_call_ids", [])), None)
        p = {k: v for k, v in parts(a).items() if k != "_tool_call_ids"} if a else None
        replies.append(wire.Reply((a or {}).get("text") or None, p or None,
                                  [{"id": c["call_id"], "name": c["tool_name"], "arguments": c["arguments_json"]}],
                                  "tool_calls", None))
    last = assistants[-1]
    p = {k: v for k, v in parts(last).items() if k != "_tool_call_ids"}
    replies.append(wire.Reply(last["text"] or None, p or None, [], "stop", None))
    meter = [r["req_bytes"] for r in map(json.loads, (trial / "agent" / "hlb-meter.jsonl").read_text().splitlines())
             if "req_bytes" in r]

    sizes: list[int] = []

    class Host:
        def __init__(self) -> None:
            self.st = runner.RunState(prefs["model"])
            self.task: str | None = task
            self.cur: dict[str, str] | None = None

        def user(self) -> str | None:
            t, self.task = self.task, None
            return t

        def interrupts(self, step: int) -> list[dict[str, str]]:
            return []

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            sizes.append(len(wire.dumps(wire.main_body(request, self.st.cfg, self.st.notes)).encode()))
            r = replies[len(sizes) - 1]
            self.st.last = r
            return wire.to_fausth(r)

        def host_values(self) -> dict[str, str]:
            return values

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if id == "fx_reply":
                return self.st.reply_hook(input)
            if id == "fx_args":
                return self.st.args_hook(input)
            if id == "fx_loop_stop":
                return self.st.loop_stop_hook(input)
            cid = next(c["id"] for c in self.st.last.calls if c["name"] == id)
            return {"ok": True, "result": results[cid]}

    end = run(runner.load(runner.HARNESS, values), Host()).entries[-1]["reason"]
    ok = sizes == meter
    print(f"  board trial regex-log (fx 0.0.16, {prefs['model']}): {len(sizes)} requests, run end {end}")
    print(f"  copy:  {sizes}\n  meter: {meter}\n  " + ("all sizes equal" if ok else "SIZES DIFFER"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
