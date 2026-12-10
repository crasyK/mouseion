"""Compaction run (2026-12-08): OpenCode 2.2.7 with `compaction: {buffer: 160000}` in opencode.json; everything else is the rec1 wrapper, unchanged.
docs/compaction-proof-plan.md, decision 26 (3)."""
from __future__ import annotations

from typing import Any

from mouseion_opencode import MouseionOpenCode


class CompactOpenCode(MouseionOpenCode):
    def _native_config(self) -> dict[str, Any]:
        config = super()._native_config()
        if "compaction" in config:
            raise ValueError("CompactOpenCode: Harbor's opencode.json already has a compaction block")
        config["compaction"] = {"buffer": 160000}
        return config
