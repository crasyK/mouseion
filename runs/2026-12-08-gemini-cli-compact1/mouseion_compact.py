"""Compaction run (2026-12-08): Gemini CLI 0.71.1 with `model.compressionThreshold: 0.03` and the `chat-compression-default` alias re-pointed to the KIT model in settings.json; everything else is the rec1 wrapper, unchanged.
docs/compaction-proof-plan.md, decision 26 (3)."""
from __future__ import annotations

from typing import Any

from mouseion_gemini_cli import MouseionGeminiCli

MODEL = "kit.glm-5.3-flash"


class CompactGeminiCli(MouseionGeminiCli):
    def _build_settings_config(self, model: str | None = None, auth_type: str | None = None) -> tuple[dict[str, Any] | None, str | None]:
        config, alias = super()._build_settings_config(model, auth_type)
        if config is None or "model" in config:
            raise ValueError("CompactGeminiCli: expected Harbor's settings without a model block")
        config["model"] = {"compressionThreshold": 0.03}
        # Gemini CLI 0.71.1's built-in alias is {modelConfig: {model: "gemini-3-pro-preview"}}; customAliases are
        # spread over the built-in ones, so this changes the summary model and nothing else (decision 26 (2)).
        config["modelConfigs"]["customAliases"]["chat-compression-default"] = {"modelConfig": {"model": MODEL}}
        return config, alias
