"""Compaction run (2026-12-08): Mistral Vibe 3.1.5 with `auto_compact_threshold = 50000` in the model entry of config.toml; everything else is the rec1 wrapper, unchanged.
docs/compaction-proof-plan.md, decision 26 (3)."""
from __future__ import annotations

from mouseion_mistral_vibe import MouseionVibe

LINE = 'thinking = "high"\n'
SETTING = "auto_compact_threshold = 50000\n"


class CompactVibe(MouseionVibe):
    def edit_command(self, command: str) -> str:
        command = super().edit_command(command)
        if "VIBE_CONFIG_EOF" in command and "[[models]]" in command:
            if command.count(LINE) != 1:
                raise ValueError("CompactVibe: the config.toml heredoc doesn't hold the model's thinking line once")
            command = command.replace(LINE, LINE + SETTING)
        return command
