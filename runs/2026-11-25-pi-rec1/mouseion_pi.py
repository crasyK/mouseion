"""Mouseion's wrapper around Harbor 0.27.0's pi adapter.

Run with:  PYTHONPATH=~/mouseion/harbor_ext harbor run -a mouseion_pi:MouseionPi ...

Changes against harbor.agents.installed.pi.Pi, nothing else:
1. models.json: adds compat.supportsDeveloperRole (default false) to the model,
   so pi sends the system prompt with the `system` role.
2. models.json: replaces the placeholder `__TRIAL__` in --base-url with the trial
   name, so every pi run gets its own recording id on the proxy
   (e.g. --base-url http://192.0.2.1:8788/r/__TRIAL__/v1).
3. After install: writes node/npm versions and the installed package tree to
   /logs/agent/pi-install.txt, so install drift is visible per trial.
"""
import shlex
import urllib.parse
from typing import Any, override

from pydantic import Field

from harbor.agents.installed.pi import Pi, PiOptions
from harbor.environments.base import BaseEnvironment

TRIAL_PLACEHOLDER = "__TRIAL__"


class MouseionPiOptions(PiOptions):
    supports_developer_role: bool = Field(
        default=False,
        description="Value for compat.supportsDeveloperRole in pi's models.json.",
    )


class MouseionPi(Pi):
    options_model = MouseionPiOptions
    options: MouseionPiOptions

    def _trial_name(self) -> str:
        # Harbor's host logs_dir is <trial dir>/agent; the trial dir is named after the trial.
        return self.logs_dir.parent.name

    @override
    def _build_custom_models_json(self, access, model_id: str) -> dict[str, Any] | None:
        models_json = super()._build_custom_models_json(access, model_id)
        if models_json is None:
            return None
        for provider in models_json["providers"].values():
            base_url = provider.get("baseUrl") or ""
            if TRIAL_PLACEHOLDER in base_url:
                provider["baseUrl"] = base_url.replace(
                    TRIAL_PLACEHOLDER, urllib.parse.quote(self._trial_name(), safe="")
                )
            for model in provider.get("models", []):
                compat = dict(model.get("compat") or {})
                compat["supportsDeveloperRole"] = self.options.supports_developer_role
                model["compat"] = compat
        return models_json

    @override
    async def install(self, environment: BaseEnvironment) -> None:
        await super().install(environment)
        out = shlex.quote(str(self.environment_logs_dir / "pi-install.txt"))
        await self.exec_as_agent(
            environment,
            command=(
                ". ~/.nvm/nvm.sh; "
                f"{{ echo node $(node --version); echo npm $(npm --version); "
                f"echo pi $(pi --version); npm ls -g --all; }} > {out} 2>&1 || true"
            ),
        )
