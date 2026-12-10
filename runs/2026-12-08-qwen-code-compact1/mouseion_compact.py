"""Compaction run (2026-12-08): Qwen Code 0.25.2 with `context.autoCompactThreshold: 0.2` in settings.json; everything else is the rec1 wrapper, unchanged.
docs/compaction-proof-plan.md, decision 26 (3)."""
from __future__ import annotations

from typing import Any

from mouseion_qwen_code import MouseionQwenCode, settings


class CompactQwenCode(MouseionQwenCode):
    def __init__(self, *args: Any, effort: str | None = "high", **kwargs: Any) -> None:
        if kwargs.get("config") is None:
            config = settings(None if effort in (None, "", "none") else effort)
            config["context"] = {"autoCompactThreshold": 0.2}
            kwargs["config"] = config
        super().__init__(*args, effort=effort, **kwargs)
