# Render OpenClaw 2026.11.1 captures into research files, host values as ${...}.
import json, re, sys, os, base64
S, OUT = sys.argv[1], sys.argv[2]
PKG = S + '/oc/inst/node_modules/openclaw'
def subst(text, run):
    t = text.replace(S + '/' + run + '/app', '${CWD}').replace(PKG, '${PKG}')
    import socket; t = t.replace('host=' + socket.gethostname(), 'host=${HOSTNAME}').replace('os=Linux 6.8.0-151-generic (x64)', 'os=${OS} ${KERNEL} (${ARCH})')
    t = t.replace('node=v24.22.3', 'node=${NODE_VERSION}')
    t = re.sub(r'\[(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{4}-\d\d-\d\d \d\d:\d\d UTC\]', '[${WEEKDAY} ${DATE} ${HH:MM} ${TZ_ABBR}]', t)
    t = t.replace('Current date: 2026-11-26', 'Current date: ${DATE}').replace('Time zone: UTC', 'Time zone: ${TZ}')
    return t
def load(run, n):
    return json.loads(subst(open(f'{S}/{run}/req{n}.json').read(), run))
A1, A2 = load('oc-run1', 1), load('oc-run1', 2)
C1, C2 = load('oc-run2', 1), load('oc-run2', 2)
open(f'{OUT}/system-prompt-2026.11.1.txt', 'w').write(A1['messages'][0]['content'] + '\n')
open(f'{OUT}/system-prompt-2026.11.1-board.txt', 'w').write(C1['messages'][0]['content'] + '\n')
msgs = []
for i, m in enumerate(A2['messages'][1:], 1):
    msgs.append(f'===== messages[{i}] role={m["role"]} =====\n{m["content"]}\n')
open(f'{OUT}/first-messages-2026.11.1.txt', 'w').write(
    '# messages[1..2] open every first request; messages[3..4] are what one failed attempt adds before the re-send.\n\n' + '\n'.join(msgs))
json.dump(A1['tools'], open(f'{OUT}/tools-2026.11.1.json', 'w'), ensure_ascii=False, indent=2)
json.dump(C1['tools'], open(f'{OUT}/tools-2026.11.1-board.json', 'w'), ensure_ascii=False, indent=2)
def short(r, label):
    r = json.loads(json.dumps(r))
    r['messages'][0]['content'] = f'<{label}>'
    r['tools'] = '<tools file, %d entries>' % len(r['tools'])
    return r
emb = None
for l in open(f'{S}/oc-run1/capture.jsonl'):
    e = json.loads(l)
    if e['kind'] == 'undici.fetch' and e['url'].endswith('/embeddings'):
        emb = {'url': '${BASE_URL}/embeddings', 'method': e['method'], 'headers': e['headers'], 'body': json.loads(subst(e['body'], 'oc-run1'))}
        break
for h in emb['headers']:
    pass
emb['headers'] = [[k, ('Bearer ${OPENAI_API_KEY}' if k.lower() == 'authorization' else v)] for k, v in zip(emb['headers'][::2], emb['headers'][1::2])] if emb['headers'] and isinstance(emb['headers'][0], str) else emb['headers']
hdr = None
for l in open(f'{S}/oc-run1/capture.jsonl'):
    e = json.loads(l)
    if e['kind'] == 'openai-sdk':
        hdr = [[k, ('Bearer ${OPENAI_API_KEY}' if k == 'authorization' else v)] for k, v in e['headers']]; break
doc = {
  '_note': 'OpenClaw 2026.11.1 POST <baseUrl>/chat/completions bodies built offline by the published package (sockets refused), recorded at the OpenAI SDK (openai 7.28.0) before sending. Pretty-printed; the wire is JSON.stringify (compact). Host values as ${...}.',
  'harbor_default': {'config': 'Harbor 0.27.0 openclaw.json (provider openai, baseUrl, apiKey, models [{id,name}]), no --thinking (refused without reasoning:true)',
                     'headers': hdr, 'first_request': short(A1, 'system-prompt-2026.11.1.txt'),
                     'compact_bytes': len(open(f'{S}/oc-run1/req1.json','rb').read()),
                     'second_attempt_after_a_failed_request': {'messages_appended': A2['messages'][3:], 'compact_bytes': len(open(f'{S}/oc-run1/req2.json','rb').read())}},
  'board_config': {'config': 'the board wiring: api openai-completions, reasoning true, compat {supportsDeveloperRole:false, supportsReasoningEffort:true}, maxTokens 131072, contextWindow 1048576, input [text,image]; --thinking high',
                   'first_request': short(C1, 'system-prompt-2026.11.1-board.txt'),
                   'compact_bytes': len(open(f'{S}/oc-run2/req1.json','rb').read())},
  'memory_embeddings_request': emb,
}
json.dump(doc, open(f'{OUT}/example-request-2026.11.1.json', 'w'), ensure_ascii=False, indent=2)
print('ok', doc['harbor_default']['compact_bytes'], doc['board_config']['compact_bytes'], len(A1['tools']), len(C1['tools']))
