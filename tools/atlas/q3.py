"""Study Q3: prompt overlap (Jaccard as similarity.csv, plus containment and the share of each prompt found in any
other) and tool-name overlap, from each entry's first main request in its round recordings (manifests under runs/,
compaction runs left out). Run from tools/atlas: python3 q3.py -> q3_prompt_overlap.csv, q3_pairs.csv, q3_tool_names.csv
Writes figures only, never texts."""
import json,glob,re,csv,itertools,collections
import sys; sys.path.insert(0,'.')
import entries as E   # run from tools/atlas; entries from the tree
M=str(E.ROOT)
src=open('extract.py').read(); ns={}; exec(src.split('def loc(paths)')[0].split("rewards={}")[0]+src.split('def loc(paths)')[0].split("rewards[p[1]]=int(p[2])")[1], ns)
parse=ns['parse']; text=ns['text']
DISP={r['harness'].lower().replace(' ','-'):r['harness'] for r in csv.DictReader(open(E.source('harnesses.csv')))}
CODING={r['harness'].lower().replace(' ','-') for r in csv.DictReader(open(E.source('harnesses.csv'))) if r.get('group')=='coding'}  # q3 is the coding set
first={}; fallback={}
for mf in E.manifests():
    if 'compact' in mf: continue
    man=json.load(open(mf)); h=man['entry'].split('/')[0]
    if h in first or h not in CODING: continue
    for r in man['recordings']:
        try: lines=[json.loads(l) for l in open(E.recording(r['recording']))]
        except Exception: continue
        for p in lines:
            if p.get('method','POST')!='POST' or not p.get('req_text'): continue
            try: b=json.loads(p['req_text'])
            except Exception: continue
            path=p.get('url_path') or p.get('path') or ''
            x=parse(b,path)
            if x and len(x[2])>0: first[h]=(b,path,x); break
            if x and h not in fallback: fallback[h]=(b,path,x)
        if h in first: break
    if h not in first and h in fallback: first[h]=fallback[h]   # Aider offers no tools: its first request
def system_text(b,fpath):
    if 'generatecontent' in fpath.lower(): return text((b.get('systemInstruction') or {}).get('parts',[]))
    if 'system' in b and '/messages' in fpath: return text(b['system'])
    if isinstance(b.get('input'),list):
        s=b.get('instructions') or ''
        for it in b['input']:
            if isinstance(it,dict) and it.get('role') in('system','developer'): s+=text(it.get('content'))
            else: break
        return s
    s=''
    for m in b.get('messages',[]):
        if isinstance(m,dict) and m.get('role') in('system','developer'): s+=text(m.get('content'))
        else: break
    return s
def toolname(t):
    if not isinstance(t,dict): return None
    return (t.get('function') or {}).get('name') or t.get('name')
def sh(s,k=5):
    t=re.findall(r'\w+',s.lower()); return {' '.join(t[i:i+k]) for i in range(max(0,len(t)-k+1))}
P={};T={}
for h,(b,path,x) in first.items():
    name=DISP.get(h,h); P[name]=sh(system_text(b,path)); T[name]={n.lower() for n in (toolname(t) for t in x[2]) if n}
names=sorted(P)
with open(E.output('q3_pairs.csv'),'w',newline='') as f:
    w=csv.writer(f); w.writerow(['harness_a','harness_b','prompt_jaccard_pct','prompt_containment_pct','tool_name_jaccard_pct','shared_tool_names'])
    for a,b in itertools.combinations(names,2):
        A,B=P[a],P[b]; j=round(100*len(A&B)/len(A|B),1) if A and B else 0
        c=round(100*len(A&B)/min(len(A),len(B)),1) if A and B else 0
        TA,TB=T[a],T[b]; tj=round(100*len(TA&TB)/len(TA|TB),1) if TA and TB else 0
        w.writerow([a,b,j,c,tj,len(TA&TB)])
with open(E.output('q3_prompt_overlap.csv'),'w',newline='') as f:
    w=csv.writer(f); w.writerow(['harness','phrases','found_in_any_other_pct','found_in_3plus_others_pct','tools'])
    cnt=collections.Counter(p for s in P.values() for p in s)
    for h in names:
        n=len(P[h]); o=sum(1 for p in P[h] if cnt[p]>=2); o3=sum(1 for p in P[h] if cnt[p]>=4)
        w.writerow([h,n,round(100*o/n,1) if n else 0,round(100*o3/n,1) if n else 0,len(T[h])])
with open(E.output('q3_tool_names.csv'),'w',newline='') as f:
    w=csv.writer(f); w.writerow(['tool_name','harnesses'])
    c=collections.Counter(n for s in T.values() for n in s)
    for n,k in c.most_common():
        if k>=2: w.writerow([n,k])
print(len(P),'entries;',sorted(set(DISP.values())-set(P)))
