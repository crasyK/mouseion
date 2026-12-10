import json,glob,re,csv,itertools,sys
sys.path.insert(0,'.')
import entries as E   # run from tools/atlas; entries from the tree
M=str(E.ROOT)
src=open('extract.py').read()
ns={}; exec(src.split('def loc(paths)')[0], ns)   # reuse text() and parse()
parse=ns['parse']; text=ns['text']
NAMES=dict(csv.reader(open('names.csv'))) if False else None
names={r['harness'] for r in csv.DictReader(open(E.source('harnesses.csv')))}
keymap={}
d=json.load(open(E.source('harnesses.json')))
DISP={'pi':'pi','hermes':'Hermes','mini-swe-agent':'mini-swe-agent','opencode':'OpenCode','kimi-code':'Kimi Code','qwen-code':'Qwen Code','codex':'Codex','openclaw':'OpenClaw','fx':'fx','dsh':'dsh','gemini-cli':'Gemini CLI','cline':'Cline','aider':'Aider','openhands-sdk':'OpenHands SDK','kilo':'Kilo','mimo-code':'MiMo Code','omp':'omp','prime-agent':'Prime Agent','goose':'Goose','swe-agent':'SWE-agent','mistral-vibe':'Mistral Vibe','minimax-code':'MiniMax Code','trae-agent':'Trae Agent','code-puppy':'Code Puppy','continue-cli':'Continue CLI'}; DISP.update(E.meta().get('display',{}))
prompts={}; reqrows=[]
for mf in E.manifests():
    if 'compaction' in mf: continue
    man=json.load(open(mf)); h=man['entry'].split('/')[0]
    tot=withtools=without=other=0; first=None
    for r in man['recordings']:
        try: lines=[json.loads(l) for l in open(E.recording(r['recording']))]
        except Exception: continue
        for p in lines:
            if p.get('method','POST')!='POST' or not p.get('req_text'): continue
            tot+=1
            try: b=json.loads(p['req_text'])
            except Exception: other+=1; continue
            path=p.get('url_path') or p.get('path') or ''
            x=parse(b,path)
            if not x: other+=1; continue
            if len(x[2])>0: withtools+=1
            else: without+=1
            if first is None and len(x[2])>0:
                first=b; fpath=path
    # system prompt text of first main request
    b=first; s=''
    if b is not None:
        if 'generatecontent' in fpath.lower(): s=text((b.get('systemInstruction') or {}).get('parts',[]))
        elif 'system' in b and '/messages' in fpath: s=text(b['system'])
        elif isinstance(b.get('input'),list):
            s=b.get('instructions') or ''
            for it in b['input']:
                if isinstance(it,dict) and it.get('role') in('system','developer'): s+=text(it.get('content'))
                else: break
        elif 'messages' in b:
            for m in b['messages']:
                if isinstance(m,dict) and m.get('role') in('system','developer'): s+=text(m.get('content'))
                else: break
    prompts[DISP[h]]=s
    n=len(man['recordings'])
    reqrows.append([DISP[h],tot,withtools,without,other,round(tot/n,1),round(withtools/n,1),round((without+other)/n,1)])
with open(E.output('requests.csv'),'w',newline='') as f:
    w=csv.writer(f); w.writerow(['harness','requests','with_tools','without_tools','other_endpoints','per_run','main_per_run','side_per_run']); w.writerows(reqrows)
def sh(s,k=5):
    t=re.findall(r'\w+',s.lower()); return {' '.join(t[i:i+k]) for i in range(max(0,len(t)-k+1))}
S={h:sh(p) for h,p in prompts.items()}
with open(E.output('similarity.csv'),'w',newline='') as f:
    w=csv.writer(f); w.writerow(['harness_a','harness_b','shared_phrases_pct'])
    for a,b in itertools.combinations(sorted(S),2):
        A,B=S[a],S[b]
        j=round(100*len(A&B)/len(A|B),1) if A and B else 0
        w.writerow([a,b,j])
rows=list(csv.DictReader(open(E.output('similarity.csv')))); rows.sort(key=lambda r:-float(r['shared_phrases_pct']))
for r in rows[:12]: print(r)
print(open(E.output('requests.csv')).read()[:500])
