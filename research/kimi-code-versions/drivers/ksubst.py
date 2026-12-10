import json,re
def subst(run_dir, body):
    return body.replace(f'{run_dir}/logs/agent/.kimi-code','/logs/agent/.kimi-code').replace(f'{run_dir}/app','/app').replace(f'{run_dir}/home','/root')
def reqs(run_dir):
    return [json.loads(l) for l in open(f'{run_dir}/capture.jsonl') if '"/chat/completions' in l or 'chat/completions' in json.loads(l).get('url','')]
