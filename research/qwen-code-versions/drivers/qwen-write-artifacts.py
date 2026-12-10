import json,sys,re,datetime
S,D=sys.argv[1],sys.argv[2]
today=datetime.date.today()
DATE=f"{today:%A}, {today:%B} {today.day}, {today.year}"
def place(run, s):
    app=f'{S}/qcap/{run}/app'; home=f'{S}/qcap/{run}/home'
    slug=re.sub(r'[^A-Za-z0-9]','-',app)
    s=s.replace(slug,'${CWD_SLUG}').replace(app,'${CWD}').replace(home,'${HOME}').replace(DATE,'${DATE}')
    s=s.replace('../home/.qwen/','../${HOME_FROM_CWD}/.qwen/')
    return s
def http(run, needle=None):
    recs=[json.loads(l) for l in open(f'{S}/qcap/{run}/capture.jsonl')]
    hs=[r for r in recs if r['kind']=='http']
    if needle: hs=[h for h in hs if needle in h['body']]
    return hs[0]
m=http('mouseion'); body=place('mouseion', m['body']); req=json.loads(body)
g=json.loads(place('git', http('git')['body']))
h=json.loads(place('harbor', http('harbor')['body']))
s2=json.loads(place('synth2', http('synth2')['body']))
open(f'{D}/system-prompt-0.25.2.txt','w').write(req['messages'][0]['content']+'\n')
open(f'{D}/system-prompt-0.25.2-git.txt','w').write(g['messages'][0]['content']+'\n')
json.dump(req['tools'], open(f'{D}/tools-0.25.2.json','w'), indent=2, ensure_ascii=False); open(f'{D}/tools-0.25.2.json','a').write('\n')
# first user message parts
with open(f'{D}/first-user-message-0.25.2.txt','w') as f:
    for i,p in enumerate(req['messages'][1]['content']):
        f.write(f'===== part {i} (type {p["type"]}) =====\n{p["text"]}\n')
with open(f'{D}/first-user-message-0.25.2-git.txt','w') as f:
    for i,p in enumerate(g['messages'][1]['content']):
        f.write(f'===== part {i} (type {p["type"]}) =====\n{p["text"]}\n')
new_msgs=s2['messages'][len(req['messages'])-0:] if False else None
# second request: messages after the first user message
first_user=s2['messages'][1]
ex={'_note':'Qwen Code 0.25.2, Harbor 0.27.0 argv, settings.json {model.generationConfig.samplingParams.reasoning_effort: "high"}, model kit.glm-5.3-flash, task regex-log, cwd ${CWD} empty and not a git repo. Rendered offline by the shipped bundle (research/qwen-code-versions/drivers). The wire is compact JSON in this key order; this file is pretty-printed. Placeholders: ${CWD} (/app under Harbor), ${CWD_SLUG} (-app), ${HOME} (/root), ${DATE} (e.g. Monday, October 19, 2026). second_request is synthetic (one invented shell call), built by injecting it into Qwen\'s own chat history.',
    'first_request_bytes_as_rendered_here': len(m['body'].encode()),
    'first_request': req,
    'second_request_messages_after_first_user_message': s2['messages'][2:],
    'second_request_first_user_message_parts': [p['text'][:60]+'…' for p in first_user['content']],
    'second_request_other_keys': {k:v for k,v in s2.items() if k not in ('messages','tools')},
    'second_request_tools_equal_first': s2['tools']==req['tools'],
    'harbor_default_without_settings_keys': [k for k in h],
}
json.dump(ex, open(f'{D}/example-request-0.25.2.json','w'), indent=2, ensure_ascii=False); open(f'{D}/example-request-0.25.2.json','a').write('\n')
# extraction and compaction system prompts (harness text only)
ext=json.loads(place('extract', http('extract','extraction subagent')['body']))
open(f'{D}/memory-extraction-system-prompt-0.25.2.txt','w').write(ext['messages'][0]['content']+'\n')
tp=ext['messages'][-1]['content'][0]['text']
open(f'{D}/memory-extraction-task-prompt-0.25.2.txt','w').write(tp.replace('/root/.qwen/projects/-app/memory','${HOME}/.qwen/projects/${CWD_SLUG}/memory').replace('/root/.qwen/memories','${HOME}/.qwen/memories').replace('Monday, October 19, 2026','${DATE}')+'\n')
cold=json.loads(place('compact-cold', http('compact-cold','state_snapshot')['body']))
open(f'{D}/compaction-prompt-0.25.2.txt','w').write(cold['messages'][0]['content']+'\n')
shared=json.loads(place('compact-shared', http('compact-shared','state_snapshot')['body']))
lastu=shared['messages'][-1]['content'][0]['text']
open(f'{D}/compaction-request-text-shared-0.25.2.txt','w').write(lastu+'\n')
print('first', len(m['body'].encode()), 'tools', len(req['tools']), 'sys', len(req['messages'][0]['content']), 'git sys', len(g['messages'][0]['content']))
print('extract sys', len(ext['messages'][0]['content']), 'cold sys', len(cold['messages'][0]['content']), 'shared last', len(lastu), lastu==cold['messages'][0]['content']+'\n\nDo not call tools; tool execution is disabled for this request. First, reason in your <analysis> block. Then, produce the <state_snapshot> XML.')
print('cold keys', [k for k in cold], 'shared keys', [k for k in shared])
print('cold directive msg', cold['messages'][-1])
