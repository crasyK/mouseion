"""The part of a Fausth host (the engine's `user`, `interrupts`, `host_values`, `model`, `call`) every runner wrote the
same way: one task, no interrupts, fixed host values. An entry's replay and live hosts subclass it and add `model`
and `call`."""
from __future__ import annotations

from typing import Any


class Host:
    def __init__(self, task: str | None = None, values: dict[str, Any] | None = None) -> None:
        self.task = task
        self.values: dict[str, Any] = values if values is not None else {}

    def user(self) -> str | None:
        """The task once, then nothing: the run ends after its first turn."""
        t, self.task = self.task, None
        return t

    def interrupts(self, step: int) -> list[dict[str, str]]:
        return []

    def host_values(self) -> dict[str, Any]:
        return self.values
