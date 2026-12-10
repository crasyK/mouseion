# Harbor 0.27.0's config patch (harbor/agents/installed/swe_agent.py, SweAgent._reasoning_config_command), verbatim,
# as the run command's heredoc gives it with `--ak reasoning_effort=high`, a key name and a base URL:
#   <venv>/bin/python -I harbor_patch.py <runtime-effective.yaml> high 0 1 1
# (Harbor runs it as `python - <path> high 0 1 1 <<'PY'`; `strip_api_base` is True, written into the script.)
import sys
import yaml

path, effort, inject_reasoning, active_openai, strip_api_key = sys.argv[1:]
with open(path) as f:
    config = yaml.safe_load(f) or {}
model = config.setdefault('agent', {}).setdefault('model', {})
if strip_api_key == '1':
    model.pop('api_key', None)
    kwargs = model.get('completion_kwargs') or {}
    kwargs.pop('api_key', None)
if True:
    model.pop('api_base', None)
    kwargs = model.get('completion_kwargs') or {}
    kwargs.pop('api_base', None)
if inject_reasoning == '1':
    kwargs = model.setdefault('completion_kwargs', {})
    if not isinstance(kwargs, dict):
        raise ValueError('SWE-agent YAML completion_kwargs must be a mapping')
    kwargs['reasoning_effort'] = effort
if active_openai == '1':
    if model.get('top_p') is not None:
        raise ValueError('OpenAI active reasoning requires YAML top_p: null')
    if 'temperature' in model and model['temperature'] not in (1, 1.0):
        raise ValueError('OpenAI active reasoning requires YAML temperature: 1')
    model['top_p'] = None
    model['temperature'] = 1
with open(path, 'w') as f:
    yaml.safe_dump(config, f, sort_keys=False)
