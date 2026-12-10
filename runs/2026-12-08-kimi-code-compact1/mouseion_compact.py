"""Compaction run (2026-12-08): kimi-code with `KIMI_MODEL_MAX_CONTEXT_SIZE=100000`; everything else is mouseion_kimi_code.py as recorded in rec1."""
from __future__ import annotations

from typing import Any

from mouseion_kimi_code import MouseionKimiCode

COMPACT_ENV = {"KIMI_MODEL_MAX_CONTEXT_SIZE": "100000"}


class CompactKimiCode(MouseionKimiCode):
    """kimi-code: the run's setting as the harness's own environment variable, on every command the agent runs."""

    async def exec_as_agent(self, environment, command: str, env: dict[str, str] | None = None,
                            cwd: str | None = None, timeout_sec: int | None = None) -> Any:
        return await super().exec_as_agent(environment, command, env={**(env or {}), **COMPACT_ENV}, cwd=cwd,
                                           timeout_sec=timeout_sec)
