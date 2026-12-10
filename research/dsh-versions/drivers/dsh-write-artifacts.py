# Writes research/dsh-versions/ artifacts from the offline captures (runs dm1, dm2, d3).
import json,sys
S,O=sys.argv[1],sys.argv[2]
def caps(R): return [json.loads(l) for l in open(R+'/capture.jsonl') if '"fetch"' in l]
def body(R,c): return json.loads(c['body'].replace(R+'/app','${CWD}'))
R1=S+'/runs/dm1'; c=caps(R1); first=body(R1,c[0]); title=body(R1,c[1])
sp=first['messages'][0]['content']
open(O+'/system-prompt-0.2.2-rc.1.txt','w').write(sp.replace('kit.glm-5.3-flash','${MODEL}')+'\n')
with open(O+'/tools-0.2.2-rc.1.json','w') as f: json.dump(first['tools'],f,indent=2,ensure_ascii=False); f.write('\n')
R3=S+'/runs/d3'; m3=body(R3,caps(R3)[0])['messages']
txt=['# dsh 0.2.2-rc.1: the user messages of the first request (headless profile, --permission-mode danger-full-access).',
     '# Each block is one Chat Completions user message (content a plain string), in request order. Placeholders: ${TASK}, ${CWD}.','',
     '=== messages[1]: the task, verbatim ===','${TASK}','',
     '=== messages[2], only when AGENTS.md or CLAUDE.md is found (example file: "# Project rules\\nAlways run tests.\\n") ===',
     m3[2]['content'],'',
     '=== last of the first user messages: the runtime-context snapshot (always; re-sent only when it changes) ===',
     first['messages'][2]['content'],'']
open(O+'/first-messages-0.2.2-rc.1.txt','w').write('\n'.join(txt))
R2=S+'/runs/dm2'; second=body(R2,caps(R2)[0]); msgs=second['messages'][:-1]   # drop the task the resume appends
assert msgs[:3]==first['messages'][:3]
note=("dsh 0.2.2-rc.1 (npm install 2026-11-26, pi-ai 1.6.1 resolved; pi-ai 1.5.0 and 1.5.2 give identical bodies), headless profile, "
 "argv as the board ran it (dsh headless --patch <p> --json --permission-mode danger-full-access -- <task>), patch drivers/dsh-patch-mouseion.yml: "
 "route 'mouseion', api openai-completions, model kit.glm-5.3-flash with reasoningEfforts declared, route reasoning high, compat.supportsDeveloperRole false, "
 "no contextWindow/maxTokens (dsh defaults 1,000,000 / 128,000), input not declared (text), web search off. Task regex-log, cwd ${CWD} (/app under Harbor). "
 "Rendered offline by dsh's own code (drivers/dcap.sh). The wire is compact JSON in this key order (JSON.stringify, non-ASCII unescaped); pretty-printed here. "
 "second_request is synthetic: one invented assistant turn (reasoning streamed as reasoning_content, a text part, one bash call whose arguments arrived as "
 "{\"description\": \"List files in /app\", \"command\": \"ls -la /app\"}) and an invented result, restored from a session log (drivers/dsh-synth.py) and built by dsh's own builder. "
 "title_request is the side call sent alongside the first request.")
def nbytes(x): return len(json.dumps(json.loads(json.dumps(x,ensure_ascii=False).replace('${CWD}','/app')),separators=(',',':'),ensure_ascii=False).encode())
ex={'_note':note,
    'first_request_bytes_with_cwd_app':nbytes(first),
    'first_request':first,
    'second_request_messages_after_the_first_three':msgs[3:],
    'second_request_other_keys_equal_first':{k:second[k] for k in second if k!='messages'}=={k:first[k] for k in first if k!='messages'},
    'title_request_bytes':nbytes(title),
    'title_request':title}
with open(O+'/example-request-0.2.2-rc.1.json','w') as f: json.dump(ex,f,indent=2,ensure_ascii=False); f.write('\n')
print('first',ex['first_request_bytes_with_cwd_app'],'title',ex['title_request_bytes'],'prompt chars',len(sp),'tools bytes',len(json.dumps(first['tools'],separators=(',',':'),ensure_ascii=False).encode()))
