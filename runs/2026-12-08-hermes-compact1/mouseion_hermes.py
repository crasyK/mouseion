"""Mouseion's Harbor wrapper for Hermes Agent 0.22.6 (recording run 1, 2026-11-25).

Harbor 0.27.0's own `Hermes` adapter as shipped, with five changes (research/hermes-versions/harbor.md §5):
1. One recording id per trial: `__TRIAL__` in the base URL (it reaches Hermes through the environment and
   config.yaml) becomes the trial's folder name, so each trial records into `recordings/<trial>.jsonl`.
2. `--reasoning high` on the `hermes chat` command (Harbor sends none, which Hermes turns into "medium"), so the
   effort matches pi's run 1.
3. The agent command waits TITLE_WAIT_S seconds after Hermes exits: the title request goes out from the gateway
   daemon after the last reply, and Harbor's teardown can otherwise cut it off (the board misses it in ~25% of
   trials). The wait adds no request of its own.
4. Harbor's install and version commands end in `hermes version`, which 0.22.6 doesn't have ("'version' is not a
   `hermes` command"; the smoke run of 2026-11-25 failed on it); the wrapper uses `hermes --version`, as the
   leaderboard's adapter did, after `hermes pm repair` (without it the second smoke run stopped at "no dependency
   environment is committed for this install; run `hermes pm repair`"; the board's adapter runs it too).
5. After the run, `/tmp/hermes` (config, state.db, sessions, memories, skills, gateway logs) is saved as
   `/logs/agent/hermes-home.tgz`, and the installed commit as `/logs/agent/hermes-install.txt`.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_hermes:MouseionHermes -m openai/<model>
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name <VAR> --api-format openai_chat_completions
     --ak version=v0.22.6 ...
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from harbor.agents.installed.hermes import Hermes

PLACEHOLDER = "__TRIAL__"
TITLE_WAIT_S = 20
RUN_MARK = "hermes --yolo chat"
PIPE_MARK = " 2>&1 | stdbuf"


class MouseionHermes(Hermes):
    def _trial(self) -> str:
        return Path(self.logs_dir).parent.name

    async def exec_as_agent(self, environment, command: str, env: dict[str, str] | None = None,
                            cwd: str | None = None, timeout_sec: int | None = None) -> Any:
        trial = self._trial()
        command = command.replace(PLACEHOLDER, trial)
        if env:
            env = {k: v.replace(PLACEHOLDER, trial) for k, v in env.items()}
        if command.endswith("hermes version"):
            command = command[: -len("hermes version")] + "hermes pm repair && hermes --version"
        if RUN_MARK in command and PIPE_MARK in command:
            command = command.replace(PIPE_MARK, " --reasoning high" + PIPE_MARK, 1) + f"; sleep {TITLE_WAIT_S}"
        return await super().exec_as_agent(environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec)

    def get_version_command(self) -> str | None:
        return 'export PATH="$HOME/.local/bin:$PATH"; hermes --version'

    async def run(self, instruction: str, environment, context) -> None:
        try:
            await super().run(instruction, environment, context)
        finally:
            try:
                await Hermes.exec_as_agent(
                    self, environment,
                    command=("(git -C \"$HOME/.hermes/hermes-agent\" describe --tags --always; "
                             "git -C \"$HOME/.hermes/hermes-agent\" rev-parse HEAD) > /logs/agent/hermes-install.txt 2>&1; "
                             "tar -C /tmp -czf /logs/agent/hermes-home.tgz hermes 2>/dev/null; true"),
                    timeout_sec=120)
            except Exception:
                pass
