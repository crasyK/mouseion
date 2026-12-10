"""Scripted model answers for deerflow_side.py: each scenario answers DeerFlow's requests in order.

- `replay:<recording.jsonl>`: the answers of a recording (Mouseion's proxy format), in its order: DeerFlow's own code
  run again on a recorded run's model answers (and, through replay_search.py, its searches) makes the same requests,
  with fresh message ids and thread id, so a world log with them comes out (the first recordings lack them: README).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class Replay:
    def __init__(self, path: str) -> None:
        self.lines = [json.loads(x) for x in Path(path).read_text("utf-8").splitlines() if x.strip()]
        self.lines = [x for x in self.lines if str(x.get("url_path", x.get("path", ""))).endswith("/chat/completions")]
        self.lines.sort(key=lambda x: x["seq"])

    def answer(self, req: Any, seq: int) -> tuple[int, str, str]:
        if seq > len(self.lines):
            return 500, json.dumps({"error": {"message": "the scenario has no more answers"}}), "application/json"
        e = self.lines[seq - 1]
        return int(e["status"]), e["resp_text"], "text/event-stream"


class _Scenarios(dict):
    def __getitem__(self, name: str) -> Any:
        if name.startswith("replay:"):
            return lambda: Replay(name.split(":", 1)[1])
        return super().__getitem__(name)


SCENARIOS: dict[str, Any] = _Scenarios()
