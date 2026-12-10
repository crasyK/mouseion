import json, sys, tempfile
from pathlib import Path
from types import SimpleNamespace

from harbor.models.model_api_format import ModelApiFormat
from mouseion_pi import MouseionPi

trial = Path(tempfile.mkdtemp()) / "fix-git__AbC123"
(trial / "agent").mkdir(parents=True)

agent = MouseionPi(
    logs_dir=trial / "agent",
    model_name="openai/kit.glm-5.3-flash",
    version="1.5.2",
    reasoning_effort="high",
    model_api="openai-completions",
    max_output_tokens=16384,
    context_window=200000,
)
print("options:", agent.options.model_dump(exclude_none=True))
print("cli flags:", agent.build_cli_flags())

access = SimpleNamespace(
    execution_base_url="http://192.0.2.1:8788/r/__TRIAL__/v1",
    resolved_base_url="http://192.0.2.1:8788/r/__TRIAL__/v1",
    model_api_format=ModelApiFormat.OPENAI_CHAT_COMPLETIONS,
    api_key="dummy-not-a-real-key",
    env={"MOUSEION_PROXY_KEY": "dummy-not-a-real-key"},
)
mj = agent._build_custom_models_json(access, "kit.glm-5.3-flash")
print(json.dumps(mj, indent=2))
m = mj["providers"]["harbor-endpoint"]
assert m["baseUrl"] == "http://192.0.2.1:8788/r/fix-git__AbC123/v1"
assert m["apiKey"] == "$MOUSEION_PROXY_KEY"
assert m["models"][0]["compat"] == {"supportsDeveloperRole": False}
assert m["models"][0]["maxTokens"] == 16384 and m["models"][0]["contextWindow"] == 200000
assert m["models"][0]["reasoning"] is True
assert "--thinking high" in agent.build_cli_flags()

a2 = MouseionPi(logs_dir=trial / "agent", model_name="openai/x", supports_developer_role="true", model_api="openai-completions")
assert a2._build_custom_models_json(access, "x")["providers"]["harbor-endpoint"]["models"][0]["compat"]["supportsDeveloperRole"] is True
print("ALL CHECKS PASSED")
