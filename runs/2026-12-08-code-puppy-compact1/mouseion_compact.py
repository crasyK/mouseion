"""Compaction run (2026-12-08): Code Puppy 0.0.971 with `context_length: 20000`, `max_output_tokens: 19200` (extra_models.json) and `protected_token_count = 4000` (puppy.cfg); everything else is the rec1 wrapper, unchanged.
docs/compaction-proof-plan.md, decision 26 (3)."""
from __future__ import annotations

from typing import Any

from mouseion_code_puppy import MouseionCodePuppy


class CompactCodePuppy(MouseionCodePuppy):
    def _build_model_definition(self, provider: str, model_id: str) -> tuple[dict[str, Any], dict[str, str]]:
        definition, env = super()._build_model_definition(provider, model_id)
        # the window, and the output cap pinned at rec1's 19,200 (15 % of the default 128,000), which a 20,000 window
        # would otherwise drop to 3,000 (research/code-puppy-versions/request-assembly.md)
        definition["context_length"] = 20000
        definition["max_output_tokens"] = 19200
        return definition, env

    def _render_puppy_cfg(self, alias: str) -> str:
        return super()._render_puppy_cfg(alias) + "protected_token_count = 4000\n"
