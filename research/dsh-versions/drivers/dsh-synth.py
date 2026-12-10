# Build a synthetic dsh session (Mouseion setup) with one finished step: reasoning + one bash call + its result.
# usage: dsh-synth.py <dm1 session.jsonl> <run app dir> <out.jsonl>
import json,sys
src,app,out=sys.argv[1:4]
_txt=open(src).read(); _old=json.loads(_txt.splitlines()[0])['cwd']
L=[json.loads(l) for l in _txt.replace(json.dumps(_old)[1:-1],json.dumps(app)[1:-1]).splitlines()]
keep=L[:16]           # header .. request/context (no title events: the resume would send a title call; captured separately)
keep[0]['cwd']=app
t=L[15]['time']+10
seq=L[15]['seq']
def ev(typ,data,**kw):
    global seq,t
    seq+=1; t+=1
    d={"type":typ,"seq":seq,"time":t,"data":data}; d.update(kw); return d
raw_args='{"description": "List files in /app", "command": "ls -la /app"}'
cid='call_mouseion_0001'
asst={"turn":1,"step":1,"message":{"role":"assistant","content":[
  {"type":"reasoning","text":"I should look at what is in /app first."},
  {"type":"text","text":"Let me look at the working directory."},
  {"type":"tool-call","id":cid,"name":"bash","arguments":raw_args}],"id":"00000000-0000-4000-8000-000000000002",
  "source":{"kind":"model","provider":"mouseion","model":"kit.glm-5.3-flash",
   "replayState":{"response":{"kind":"pi-ai","version":2,"api":"openai-completions","provider":"mouseion","model":"kit.glm-5.3-flash","responseModel":"kit.glm-5.3-flash","responseId":"chatcmpl-synthetic","stopReason":"toolUse"},
    "blocks":[{"type":"reasoning","thinkingSignature":"reasoning_content"},{"type":"text"},{"type":"tool-call"}]}}},
  "usage":{"inputTokens":5000,"outputTokens":60,"totalTokens":5060},"stream":[]}
keep.append(ev("assistant/message",asst,surfaceOp="append"))
keep.append(ev("tool/call",{"turn":1,"step":1,"callId":cid,"name":"bash","arguments":raw_args}))
res={"turn":1,"step":1,"message":{"role":"tool","source":{"kind":"tool","callId":cid},"toolCallId":cid,
  "content":[{"type":"text","text":"total 8\ndrwxr-xr-x 2 root root 4096 Nov 26 07:00 .\ndrwxr-xr-x 1 root root 4096 Nov 26 07:00 ..\n"}],"isError":False,"id":"00000000-0000-4000-8000-000000000001"}}
keep.append(ev("tool/result",res,sourceEventSeqs=[seq],surfaceOp="append"))
keep.append(ev("step/end",{"turn":1,"step":1}))
open(out,'w').write('\n'.join(json.dumps(x,separators=(',',':'),ensure_ascii=False) for x in keep)+'\n')
