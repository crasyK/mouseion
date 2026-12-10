# Render Codex 0.162.1 captures (rollout-trace payloads) into research files with host values as ${...}.
import json, re, sys, os
S = sys.argv[1]; OUT = sys.argv[2]
T1 = [os.path.join(S, 'codex-run1/trace', d) for d in os.listdir(os.path.join(S, 'codex-run1/trace'))][0]
ev = [json.loads(l) for l in open(os.path.join(T1, 'trace.jsonl'))]
p1 = [e['payload']['request_payload']['path'] for e in ev if e['payload']['type'] == 'inference_started'][0]
harbor = json.load(open(os.path.join(T1, p1)))
custom = json.load(open(os.path.join(S, 'codex-run2/first-request.json')))
board = json.load(open(os.path.join(S, 'codex-run3/first-request.json')))
resume = json.load(open(os.path.join(S, 'codex-run2/resume-request.json')))

def subst(obj, run):
    s = json.dumps(obj, ensure_ascii=False)
    base = os.path.join(S, run)
    s = s.replace(base + '/codex-home', '${CODEX_HOME}').replace(base + '/app', '${CWD}')
    s = s.replace('<current_date>2026-11-26</current_date>', '<current_date>${DATE}</current_date>')
    s = s.replace('<timezone>Etc/UTC</timezone>', '<timezone>${TZ}</timezone>')
    s = s.replace('<shell>bash</shell>', '<shell>${SHELL_NAME}</shell>')
    return json.loads(s)

def ids(obj):
    """Replace run-specific ids by named placeholders, consistently."""
    s = json.dumps(obj, ensure_ascii=False)
    names = {}
    th = obj.get('prompt_cache_key')
    if th: names[th] = '${THREAD_ID}'
    md = obj.get('client_metadata') or {}
    if md.get('turn_id'): names[md['turn_id']] = '${TURN_ID}'
    if md.get('x-codex-installation-id'): names[md['x-codex-installation-id']] = '${INSTALLATION_ID}'
    tm = json.loads(md.get('x-codex-turn-metadata', '{}'))
    if tm.get('context_window_id'): names[tm['context_window_id']] = '${CONTEXT_WINDOW_ID}'
    if tm.get('turn_started_at_unix_ms'): names[str(tm['turn_started_at_unix_ms'])] = '${TURN_STARTED_AT_MS}'
    k = 0
    for it in obj['input']:
        i = it.get('id')
        if i and i not in names:
            if it.get('role') == 'developer' and 'You are a coding agent' in json.dumps(it):
                names[i] = 'msg_${UUIDV5(THREAD_ID, base_instructions)}'
            elif re.match(r'msg_[0-9a-f]{8}-', i):
                k += 1; names[i] = 'msg_${UUIDV7_%d}' % k
        meta = it.get('internal_chat_message_metadata_passthrough') or {}
        if 'create_time' in meta:
            names[repr(meta['create_time'])] = '${CREATE_TIME}'
    for a in sorted(names, key=len, reverse=True):
        s = s.replace(a, names[a])
    s = s.replace('"create_time": ${CREATE_TIME}', '"create_time": "${CREATE_TIME (a JSON number)}"')
    return json.loads(s)

H = ids(subst(harbor, 'codex-run1')); C = ids(subst(custom, 'codex-run2')); B = ids(subst(board, 'codex-run3'))
R = ids(subst(resume, 'codex-run2'))

# system prompt (base instructions, developer message 1) and the other context messages
base = harbor['input'][0]['content'][0]['text']
assert base == custom['input'][0]['content'][0]['text'] == board['input'][0]['content'][0]['text']
open(os.path.join(OUT, 'system-prompt-0.162.1.txt'), 'w').write(base + '\n')
parts = []
for i, it in enumerate(H['input'][1:], 1):
    for j, c in enumerate(it['content']):
        parts.append('===== input[%d] role=%s content[%d] (%s) =====\n%s\n' % (i, it['role'], j, c['type'], c['text']))
open(os.path.join(OUT, 'first-messages-0.162.1.txt'), 'w').write('\n'.join(parts))

json.dump(harbor['tools'], open(os.path.join(OUT, 'tools-0.162.1.json'), 'w'), ensure_ascii=False, indent=2)
json.dump(board['tools'], open(os.path.join(OUT, 'tools-0.162.1-websearch-off-multiagent-off.json'), 'w'), ensure_ascii=False, indent=2)

def shorten(req):
    r = json.loads(json.dumps(req))
    r['input'][0]['content'][0]['text'] = '<system-prompt-0.162.1.txt, 16,979 chars>'
    r['tools'] = '<tools-0.162.1.json (9 entries) or tools-0.162.1-websearch-off-multiagent-off.json (7)>'
    return r

doc = {
  '_note': 'Codex 0.162.1 POST <base_url>/responses bodies captured offline (rollout trace, sockets blocked), in Codex key order. '
           'Pretty-printed here; the wire is serde_json::to_vec (compact, UTF-8, no ASCII escaping). Host values as ${...}. '
           'client_metadata is a Rust HashMap: its key order differs from request to request (even between retries).',
  'harbor_default_builtin_openai_provider': {'first_request': shorten(H), 'compact_bytes_as_captured': len(json.dumps(harbor, ensure_ascii=False, separators=(",", ":")).encode())},
  'custom_provider_wire_api_responses': {'first_request': shorten(C), 'compact_bytes_as_captured': len(json.dumps(custom, ensure_ascii=False, separators=(",", ":")).encode())},
  'custom_provider_web_search_disabled_multi_agent_off': {'first_request': shorten(B), 'compact_bytes_as_captured': len(json.dumps(board, ensure_ascii=False, separators=(",", ":")).encode())},
  'custom_provider_second_turn_after_one_tool_round': {
      '_note': 'codex exec resume of a rollout holding one crafted tool round (ids rs_/fc_/msg_ and texts are stand-ins for what the proxy would hand back). Shows how history items go back.',
      'input': R['input'][1:], 'other_keys_as_first_request': [k for k in R if k != 'input']},
}
doc['custom_provider_second_turn_after_one_tool_round']['input'][0:3] = ['<input[1..3] as in first_request>']
json.dump(doc, open(os.path.join(OUT, 'example-request-0.162.1.json'), 'w'), ensure_ascii=False, indent=2)
print('ok', {k: v.get('compact_bytes_as_captured') for k, v in doc.items() if isinstance(v, dict)})
