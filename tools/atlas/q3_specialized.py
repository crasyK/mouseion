"""Study Q3 over all 53 entries (coding + specialized; addendum 2026-12-10, docs/study/specialized.md; round S3 added).
Same method as q3.py: each entry's first main request (the first with tools, else the first) in its round recordings
(manifests under runs/, compaction runs left out); five-word-phrase Jaccard and containment of system prompts,
tool-name overlap, tool capabilities (cats.py's categories). Sensitivity for multi-stage entries: the union of every
distinct system prompt in the entry's first recording. Run from tools/atlas: python3 q3_specialized.py
Writes figures only, never texts (Open Deep Research's questions and every prompt stay out of the outputs)."""
import json,glob,re,csv,itertools,collections,statistics as st
import sys; sys.path.insert(0,'.')
import entries as E   # run from tools/atlas; entries from the tree
M=str(E.ROOT)
src=open('extract.py').read(); ns={}; exec(src.split('def loc(paths)')[0].split("rewards={}")[0]+src.split('def loc(paths)')[0].split("rewards[p[1]]=int(p[2])")[1], ns)
parse=ns['parse']; text=ns['text']
q3=open('q3.py').read(); ns2={'text':text,'re':re}
for fn in ('system_text','toolname','sh'):
    exec(re.search(r'(def '+fn+r'\(.*?)(?=\ndef |\nP=)',q3,re.S).group(1),ns2)
system_text,toolname,sh=ns2['system_text'],ns2['toolname'],ns2['sh']
cats_src=open('cats.py').read(); CATS=eval(re.search(r'CATS=(\[.*?\n\])',cats_src,re.S).group(1))
SPEC={'aide':'AIDE','browser-use':'browser-use','pine':'pine','open-deep-research':'Open Deep Research','nod':'Nod',
 'pr-agent':'PR-Agent','little-coder':'little-coder','vanna':'Vanna','agentlab':'AgentLab','stagehand':'Stagehand',
 'gpt-researcher':'GPT-Researcher','storm':'STORM','dr-tulu2':'DR Tulu 2','chatdev':'ChatDev','prospero':'Prospero',
 'rd-agent':'R&D-Agent','deerflow':'DeerFlow','dbgpt':'DB-GPT'}
SPEC.update({k:v[0] for k,v in E.meta().get('special',{}).items()})
DISP={r['harness'].lower().replace(' ','-'):r['harness'] for r in csv.DictReader(open(E.source('harnesses.csv')))}; DISP.update(SPEC)
PRIV=set(E.meta().get('proprietary',[]))   # the closed originals
first={}; fallback={}; allsys={}
for mf in E.manifests():
    if 'compact' in mf: continue
    man=json.load(open(mf)); h=man['entry'].split('/')[0]
    if h in first: continue
    for k,r in enumerate(man['recordings']):
        try: lines=[json.loads(l) for l in open(E.recording(r['recording']))]
        except Exception: continue
        for p in lines:
            if p.get('method','POST')!='POST' or not p.get('req_text'): continue
            try: b=json.loads(p['req_text'])
            except Exception: continue
            path=p.get('url_path') or p.get('path') or ''
            x=parse(b,path)
            if not x: continue
            if k==0 or h not in allsys: allsys.setdefault(h,set()).add(system_text(b,path))
            if len(x[2])>0 and h not in first: first[h]=(b,path,x)
            if h not in fallback: fallback[h]=(b,path,x)
        if h in first: break
    if h not in first and h in fallback: first[h]=fallback[h]
P={};T={};U={};SZ={}
for h,(b,path,x) in first.items():
    n=DISP.get(h,h); s=system_text(b,path); P[n]=sh(s); U[n]=set().union(*(sh(t) for t in allsys.get(h,{s})))
    T[n]={t.lower() for t in (toolname(t) for t in x[2]) if t}
    SZ[n]=dict(system_chars=len(s),tools=len(x[2]),tool_schema_bytes=len(json.dumps(x[2],ensure_ascii=False).encode()),
               distinct_system_prompts=len(allsys.get(h,set())),wire=x[0],set='specialized' if h in SPEC else 'coding',private=h in PRIV)
SET={n:SZ[n]['set'] for n in SZ}
names=sorted(P)
with open(E.output('q3_pairs_all.csv'),'w',newline='') as f:
    w=csv.writer(f); w.writerow(['set_a','harness_a','set_b','harness_b','prompt_jaccard_pct','prompt_containment_pct','tool_name_jaccard_pct','shared_tool_names','all_prompts_jaccard_pct'])
    for a,b in itertools.combinations(names,2):
        A,B=P[a],P[b]; j=round(100*len(A&B)/len(A|B),1) if A and B else 0
        c=round(100*len(A&B)/min(len(A),len(B)),1) if A and B else 0
        TA,TB=T[a],T[b]; tj=round(100*len(TA&TB)/len(TA|TB),1) if TA and TB else 0
        UA,UB=U[a],U[b]; uj=round(100*len(UA&UB)/len(UA|UB),1) if UA and UB else 0
        w.writerow([SET[a],a,SET[b],b,j,c,tj,len(TA&TB),uj])
cnt=collections.Counter(p for s in P.values() for p in s)
with open(E.output('q3_entries_all.csv'),'w',newline='') as f:
    w=csv.writer(f); w.writerow(['set','harness','private','wire','system_chars','distinct_system_prompts','phrases','found_in_any_other_pct','tools','tool_schema_bytes','capabilities'])
    for h in names:
        n=len(P[h]); o=sum(1 for p in P[h] if cnt[p]>=2)
        caps=sorted({next((c for c,rx in CATS if re.search(rx,t)),'other') for t in T[h]})
        z=SZ[h]; w.writerow([z['set'],h,int(z['private']),z['wire'],z['system_chars'],z['distinct_system_prompts'],n,round(100*o/n,1) if n else 0,z['tools'],z['tool_schema_bytes'],';'.join(caps)])
with open(E.output('q3_tool_names_all.csv'),'w',newline='') as f:
    w=csv.writer(f); w.writerow(['tool_name','harnesses','coding','specialized'])
    c=collections.Counter(t for s in T.values() for t in s)
    for t,k in c.most_common():
        if k>=2: w.writerow([t,k,sum(t in T[n] for n in names if SET[n]=='coding'),sum(t in T[n] for n in names if SET[n]=='specialized')])
print(len(P),'entries;',sorted(set(DISP.values())-set(P)))
