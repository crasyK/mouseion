"""Write research artifacts from a driver recording: system prompt template, tools, example request.
   capture.py kilo|mimo <outdir of the main scenario> <outdir of the git scenario> <research dir> <version>"""
import json, sys, re
kind, run, gitrun, dest, ver = sys.argv[1:6]
import os
run = os.path.abspath(run); gitrun = os.path.abspath(gitrun)
def chats(p):
    L = [json.loads(l) for l in open(p + '/recording.jsonl')]
    return [e for e in L if e['url_path'] == '/v1/chat/completions']
C = chats(run)
title_mark = 'You are a title generator' if kind == 'kilo' else 'Generate only a title'
main = [e for e in C if title_mark not in e['req_text'][:3000]]
title = [e for e in C if title_mark in e['req_text'][:3000]]
b = json.loads(main[0]['req_text'])
system = b['messages'][0]['content']
app = run + '/app'
xdg_cfg = run + '/home/.config'
xdg_data = run + '/xdg/data'
tpl = system
if kind == 'kilo':
    m = re.search(r"Today's date: (.*)\n", tpl)
    tpl = (tpl.replace(m.group(0), "Today's date: ${DATE}\n")
           .replace('You are powered by the model named kit.glm-5.3-flash. The exact model ID is kit/kit.glm-5.3-flash',
                    'You are powered by the model named ${MODEL_ID}. The exact model ID is ${PROVIDER_ID}/${MODEL_ID}')
           .replace('Is directory a git repo: no', 'Is directory a git repo: ${GIT}')
           .replace(xdg_cfg + '/kilo/', '${XDG_CONFIG_HOME}/kilo/'))
else:
    tpl = tpl.replace(xdg_data, '${XDG_DATA_HOME}')
assert run not in tpl, [l for l in tpl.splitlines() if run in l][:3]
open(f'{dest}/system-prompt-{ver}.txt', 'w').write(tpl)
tools = b['tools']
open(f'{dest}/tools-{ver}.json', 'w').write(json.dumps(tools, indent=2, ensure_ascii=False) + '\n')
def scrub(o):
    s = json.dumps(o, ensure_ascii=False)
    s = s.replace(run + '/app', '/app').replace(run[1:] + '/app', 'app').replace(run + '/xdg/data', '/logs/agent/xdg-data').replace(run + '/home', '/root')
    return json.loads(s)
later = json.loads(main[2]['req_text'])
ex = {
  'note': f'Requests as {"Kilo CLI" if kind=="kilo" else "MiMo Code"} {ver} builds them (offline driver, scenario {run.split("/")[-1]}), pretty-printed here; the wire is compact JSON in this key order. The driver scratch paths are mapped to container paths: the task dir to /app, XDG data to /logs/agent/xdg-data, HOME to /root (Message time and ids come from the driver run). System prompt: see system-prompt-{ver}.txt. Tools: see tools-{ver}.json.',
  'first_request_bytes': len(main[0]['req_text'].encode()),
  'first_request': scrub({**b, 'messages': [{'role': 'system', 'content': f'<system-prompt-{ver}.txt, host values filled>'}] + b['messages'][1:], 'tools': f'<{len(tools)} tools, tools-{ver}.json>'}),
  'third_request_messages_after_the_first_user': scrub(later['messages'][2:]),
  'title_request': scrub(json.loads(title[0]['req_text'])) if title else None,
}
open(f'{dest}/example-request-{ver}.json', 'w').write(json.dumps(ex, indent=2, ensure_ascii=False) + '\n')
print(len(system), len(tpl), len(tools), [t['function']['name'] for t in tools])
