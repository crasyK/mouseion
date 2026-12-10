import json,sys,datetime
S,D=sys.argv[1],sys.argv[2]
sys.path.insert(0,S+'/scripts'); import ksubst
DATE=datetime.date.today().isoformat()
def load(run):
    d=f'{S}/kcap/{run}'; r=ksubst.reqs(d)[0]
    body=r['body'].replace(f'{d}/logs/agent/.kimi-code','${KIMI_CODE_HOME}').replace(f'{d}/app','${CWD}').replace(f'{d}/home','${HOME}')
    j=json.loads(body)
    body=body.replace(j['prompt_cache_key'],'${SESSION_ID}').replace(f"Today's date is {DATE}","Today's date is ${DATE}")
    return r, json.loads(body)
r,m=load('mouseion'); _,g=load('git'); _,s2=load('synth2'); _,h=load('harbor'); _,t=load('thinkonly')
open(f'{D}/system-prompt-2.2.0.txt','w').write(m['messages'][0]['content']+'\n')
open(f'{D}/system-prompt-2.2.0-git-agents-md.txt','w').write(g['messages'][0]['content']+'\n')
json.dump(m['tools'], open(f'{D}/tools-2.2.0.json','w'), indent=2, ensure_ascii=False); open(f'{D}/tools-2.2.0.json','a').write('\n')
ex={'_note':'Kimi Code 2.2.0, Harbor 0.27.0 argv and env (KIMI_MODEL_PROVIDER_TYPE=openai, KIMI_CODE_HOME, telemetry and auto-update off, NO_COLOR), config.toml [thinking] enabled = true, effort = "high", KIMI_MODEL_CAPABILITIES unset (default image_in,thinking: 26 tools), model kit.glm-5.3-flash, task regex-log, cwd ${CWD} empty. Rendered offline by the shipped dist/main.mjs (research/kimi-code-versions/drivers). The wire is compact JSON in this key order; pretty-printed here. Placeholders: ${CWD} (/app under Harbor), ${DATE} (YYYY-MM-DD), ${SESSION_ID} (session_<uuid4>, new per run). second_request is synthetic (one invented Bash call; KIT streams reasoning as reasoning_content and arguments with ": " separators, both sent back as received), built by Kimi\'s own request builder.',
    'first_request_bytes_as_rendered_here': len(r['body'].encode()),
    'first_request': m,
    'second_request_messages_after_the_three_user_messages': s2['messages'][4:],
    'second_request_other_keys_equal_first': {k:v for k,v in s2.items() if k not in('messages','tools')}=={k:v for k,v in m.items() if k not in('messages','tools')},
    'harbor_default_without_config_toml_keys': [k for k in h],
    'capabilities_thinking_only_tool_count': len(t['tools']),
}
json.dump(ex, open(f'{D}/example-request-2.2.0.json','w'), indent=2, ensure_ascii=False); open(f'{D}/example-request-2.2.0.json','a').write('\n')
with open(f'{D}/first-messages-2.2.0.txt','w') as f:
    for i,x in enumerate(m['messages'][1:],1):
        f.write(f'===== messages[{i}] role {x["role"]} =====\n{x["content"]}\n')
print('first bytes', len(r['body'].encode()), 'sys', len(m['messages'][0]['content']), 'tools', len(m['tools']), len(json.dumps(m['tools'],separators=(',',':'),ensure_ascii=False).encode()))
for x in s2['messages'][4:]: print(json.dumps(x, ensure_ascii=False)[:400])
