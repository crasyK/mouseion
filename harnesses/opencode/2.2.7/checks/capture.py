"""Write research artifacts from a driver recording: system prompt template, tools, example request."""
import json, sys, re
rec, workdir, out = sys.argv[1], sys.argv[2], sys.argv[3]
L = [json.loads(l) for l in open(rec)]
chat = [e for e in L if e['url_path'] == '/v1/chat/completions']
main = [e for e in chat if 'You name conversations' not in e['req_text']]
title = [e for e in chat if 'You name conversations' in e['req_text']]
b = json.loads(main[0]['req_text'])
system = b['messages'][0]['content']
m = re.search(r"Today's date: (.*)\n", system)
tpl = (system.replace(workdir, '${CWD}', 1).replace(workdir, '${ROOT}', 1)
       .replace(m.group(0), "Today's date: ${DATE_STRING}\n")
       .replace('- Name: kit.glm-5.3-flash', '- Name: ${MODEL_NAME}').replace('- Provider ID: openai', '- Provider ID: ${PROVIDER}')
       .replace('- Model ID: kit.glm-5.3-flash', '- Model ID: ${MODEL}')
       .replace('Is directory a git repo: no', 'Is directory a git repo: ${GIT}'))
open(f'{out}/system-prompt-2.2.7.txt', 'w').write(tpl)
tools = b['tools']
open(f'{out}/tools-2.2.7.json', 'w').write(json.dumps(tools, indent=2, ensure_ascii=False) + '\n')
ex = {
  'note': 'Requests as OpenCode 2.2.7 builds them (driver scenario s1), pretty-printed here; the wire is compact JSON in this key order. System prompt shortened: see system-prompt-2.2.7.txt. Tools: see tools-2.2.7.json.',
  'first_request_bytes': len(main[0]['req_text']),
  'first_request': {**b, 'messages': [{'role': 'system', 'content': '<system-prompt-2.2.7.txt, host values filled>'}] + b['messages'][1:], 'tools': f'<{len(tools)} tools, tools-2.2.7.json>'},
  'later_request_new_messages': json.loads(main[2]['req_text'])['messages'][2:],
  'title_request': json.loads(title[0]['req_text']),
}
open(f'{out}/example-request-2.2.7.json', 'w').write(json.dumps(ex, indent=2, ensure_ascii=False) + '\n')
print(len(system), len(tpl), len(tools), [t['function']['name'] for t in tools])
