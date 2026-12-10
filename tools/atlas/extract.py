import json,glob,os,re,statistics as st
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(globals().get('__file__', 'extract.py'))))
import entries as E
M=str(E.ROOT); S=str(E.OUT)   # entries from the tree (entries.py); outputs in OUT
PRIV=E.PRIV
ROUND={'pi':1,'hermes':1,'mini-swe-agent':1,'opencode':1,'kimi-code':2,'qwen-code':2,'codex':2,'openclaw':2,'fx':3,'dsh':3,'gemini-cli':4,'cline':4,'aider':4,'openhands-sdk':4,'kilo':5,'mimo-code':5,'omp':5,'prime-agent':5,'goose':5,'swe-agent':7,'mistral-vibe':7,'minimax-code':7,'trae-agent':8,'code-puppy':8,'continue-cli':8}
ROUND.update(E.meta().get('round',{}))
rewards={}
KNOWN={'pi':9,'hermes':8,'mini-swe-agent':10,'opencode':10,'kimi-code':10,'qwen-code':10,'codex':8,'fx':10,'dsh':10}
for vf in glob.glob(S+'/rec-verdicts*.txt'):
    for l in open(vf):
        p=l.split()
        if len(p)>=3 and p[2] in('0','1'): rewards[p[1]]=int(p[2])
def text(c):
    if isinstance(c,str): return c
    if isinstance(c,list): return ''.join(text(x.get('text') if isinstance(x,dict) and 'text' in x else (x.get('content') if isinstance(x,dict) else x)) for x in c)
    if isinstance(c,dict): return text(c.get('text') or c.get('content') or '')
    return ''
def parse(b,path):
    """-> wire, system chars, tools(list), context chars (non-system messages), n messages"""
    tools=b.get('tools') or []
    tools=[f for t in tools for f in (t.get('tools') if isinstance(t,dict) and t.get('type')=='namespace' else [t])]
    if 'generatecontent' in path.lower():
        sysc=len(text((b.get('systemInstruction') or {}).get('parts',[])))
        tl=[f for t in tools for f in t.get('functionDeclarations',[])] or tools
        ctx=sum(len(text(c.get('parts',[]))) for c in b.get('contents',[]))
        return 'gemini',sysc,tl,ctx,len(b.get('contents',[]))
    if 'messages' in b and 'system' in b and 'anthropic' not in path and ('/messages' in path):
        sysc=len(text(b['system'])); ctx=sum(len(text(m.get('content'))) for m in b['messages'])
        return 'anthropic',sysc,tools,ctx,len(b['messages'])
    if 'input' in b and isinstance(b['input'],list):
        sysc=len(b.get('instructions') or ''); ctx=0
        lead=True
        for it in b['input']:
            if not isinstance(it,dict): ctx+=len(str(it)); continue
            r=it.get('role'); t=len(text(it.get('content')))
            if lead and r in('system','developer'): sysc+=t
            else: lead=False; ctx+=t
        return 'responses',sysc,tools,ctx,len(b['input'])
    if 'messages' in b:
        sysc=0; ctx=0; lead=True
        for m in b['messages']:
            if not isinstance(m,dict): continue
            t=len(text(m.get('content')))
            if lead and m.get('role') in('system','developer'): sysc+=t
            else: lead=False; ctx+=t
        return 'chat',sysc,tools,ctx,len(b['messages'])
    return None
def loc(paths):
    n=0
    for p in paths:
        try: n+=sum(1 for l in open(p,errors='ignore') if l.strip())
        except Exception: pass
    return n
out=[]
for mf in E.manifests():
    d=json.load(open(mf)); h,v=d['entry'].split('/')
    if 'compaction' in mf: continue
    recs=[r['recording'] for r in d['recordings']]
    per=[]; mains=[]; maxreq=0; wires=set(); tools_n=set()
    for r in recs:
        try: lines=[json.loads(l) for l in open(E.recording(r))]
        except Exception: continue
        posts=[l for l in lines if l.get('method','POST')=='POST' and l.get('req_text')]
        per.append(len(posts))
        best=None
        for p in posts:
            try: b=json.loads(p['req_text'])
            except Exception: continue
            path=p.get('url_path') or p.get('path') or ''
            maxreq=max(maxreq,len(p['req_text'].encode()))
            x=parse(b,path)
            if not x: continue
            if best is None or len(json.dumps(x[2]))>len(json.dumps(best[1][2])): best=(p,x,b)
        if best: mains.append(best)
    if not mains: continue
    # main conversation: the most common tool count among best picks; first request of the smoke
    p,x,b=mains[0]
    wire,sysc,tools,ctx,nm=x
    hd=str(E.entry_dir(h,v))
    yamls=[f for f in glob.glob(hd+'/*.yaml')+glob.glob(hd+'/*.yml')]
    yb=sum(os.path.getsize(f) for f in yamls); yl=loc(yamls)
    runner=[f for ext in('ts','py','rs') for f in glob.glob(f'{hd}/*.{ext}')+glob.glob(f'{hd}/src/*.{ext}')]
    lang=('Rust' if any(f.endswith('.rs') for f in runner) else 'TypeScript' if any(f.endswith('.ts') for f in runner) else 'Python')
    trials=[r for r in recs]
    rw=[rewards[t] for t in trials[-10:] if t in rewards]
    if h in KNOWN: rw=[1]*KNOWN[h]+[0]*(10-KNOWN[h])
    tb=json.dumps(tools,ensure_ascii=False).encode()
    out.append(dict(harness=h,version=v,round=ROUND.get(h),private=h in PRIV,wire=wire,runner=lang,
        system_chars=sysc,tools=len(tools),tool_names=[ (t.get('function') or t).get('name') or t.get('name') for t in tools if isinstance(t,dict)],
        tools_bytes=len(tb),first_request_bytes=len(p['req_text'].encode()),first_context_chars=ctx,first_messages=nm,
        max_request_bytes=maxreq,recordings=len(recs),requests_per_recording=round(st.mean(per),1) if per else None,
        requests_total=sum(per),harness_yaml_files=len(yamls),harness_yaml_bytes=yb,harness_yaml_lines=yl,runner_files=len(runner),runner_lines=loc(runner),
        rewards=sum(rw) if rw else None,rewards_of=len(rw)))
json.dump(out,open(E.output('harnesses.json'),'w'),indent=1)
for o in out: print(f"{o['harness']:16} {o['wire']:9} sys={o['system_chars']:6} tools={o['tools']:3} tb={o['tools_bytes']:6} first={o['first_request_bytes']:7} yaml={o['harness_yaml_lines']:5} run={o['runner_lines']:5} req/rec={o['requests_per_recording']} rw={o['rewards']}/{o['rewards_of']}")
