"""Which Fausth 0.7.5 primitives each entry uses (study Q1). Run from the mouseion root:
python3 tools/atlas/primitives.py > tools/atlas/primitives.csv
Scope as tools/atlas/sizes.py: the entry folder's top-level *.yaml (main harness and side agents), and for the
binding-side columns (`b_*`) its runner files. File columns read the YAML; `b_*` columns grep the runner for a
decision literal on a line within two lines of the word `decision` (a proxy: the binding can return it)."""
import glob,os,re,csv,sys,yaml,collections
EVENTS=['session_start','user_prompt','pre_request','post_response','pre_check','pre_tool','post_tool','stop','interrupt']
UNITS=['steps','replies','calls','failed_calls','fired','messages','tokens']
DECISIONS=['add_context','replace_context','rewrite','retry','continue','modify','replace','reject','deny','end']
NAMES={}
def walk(x):
    if isinstance(x,dict):
        yield x
        for v in x.values(): yield from walk(v)
    elif isinstance(x,list):
        for v in x: yield from walk(v)
def conds(w):
    if w is None: return []
    return w if isinstance(w,list) else [w]
rows=[]
for d in sorted(glob.glob('harnesses/*/*/')):
    entry=d.split('/')[1]; f=collections.Counter()
    files=sorted(glob.glob(d+'*.yaml'))
    f['files']=len(files)
    for p in files:
        raw=open(p).read(); doc=yaml.safe_load(raw) or {}
        main=os.path.basename(p)=='harness.yaml'
        f['includes']+=raw.count('$include')
        if main:
            f['tools']=len(doc.get('tools') or {}); f['handlers']=len(doc.get('handlers') or {})
            f['hooks']=len(doc.get('hooks') or [])
        for k in ['limits','texts','argument_text','host_values','check_arguments','name_match','name_shown','tool_concurrency','request']:
            if k in doc and doc[k] not in (None,{},[]): f['top_'+k]=1
        if isinstance(doc.get('argument_text'),str): f['argument_text='+doc['argument_text']]=1
        for hv in doc.get('host_values') or []:
            if isinstance(hv,dict) and hv.get('refresh'): f['host_value_refresh']+=1
        f['texts_n']+=len(doc.get('texts') or {})
        for t in (doc.get('tools') or {}).values():
            t=t or {}
            if t.get('aliases'): f['tool_aliases']+=1
            if 'offered' in t: f['tool_offered']+=1
            if t.get('detach'): f['detach']+=1
            if 'check_arguments' in t: f['tool_check_arguments']+=1
            if 'output' in t: f['tool_output_schema']+=1
        for h in (doc.get('handlers') or {}).values():
            h=h or {}
            if h.get('history'): f['launched_from_history']+=1
            if h.get('detach'): f['detach']+=1
        for h in doc.get('hooks') or []:
            ev=h.get('on',h.get(True)); f['on_'+ev]+=1  # PyYAML reads the key `on` as true
            if h.get('refresh'): f['hook_refresh']+=1
            run=h.get('run','')
            if run.startswith('core_'): f['run_'+run]+=1
            else: f['run_binding']+=1
            for c in conds(h.get('when')):
                if 'count' in c:
                    f['when_count_'+c['count']]+=1
                    for s in (c['since'] if isinstance(c.get('since'),list) else [c['since']] if 'since' in c else []):
                        f['since_'+(s if s.startswith('@') else 'tool')]+=1
                    for b in ('min','max'):
                        v=c.get(b)
                        if isinstance(v,list) or isinstance(v,dict): f['tokens_relative_bound']+=1
                if 'streak' in c:
                    f['when_streak_'+c['streak']]+=1
                    if 'same' in c: f['streak_same_'+c['same']]+=1
                    if 'where' in c: f['streak_where']+=1
                    for s in (c['since'] if isinstance(c.get('since'),list) else [c['since']] if 'since' in c else []):
                        f['since_'+(s if s.startswith('@') else 'tool')]+=1
            if h.get('when') is not None: f['hooks_with_when']+=1
            if 'cut' in h:
                c=h['cut']; f['cut']+=1; f['cut_'+('tokens' if 'tokens' in c else 'messages')]+=1
                if 'at' in c: f['cut_at_'+c['at']]+=1
            w=h.get('with') or {}
            if re.search(r'\$\{[A-Z_]+',str(w)): f['with_host_values']+=1
            if any(isinstance(x,dict) and 'group' in x for x in walk(w)): f['context_group']+=1
            if isinstance(w,dict) and w.get('message'): f['context_message']+=1
            for k in ('transient','join','lead','wrap'):
                if any(isinstance(x,dict) and k in x for x in walk(w)): f['with_'+k]+=1
            if h.get('on_failure')=='skip': f['on_failure_skip']+=1
    src=[]
    for p in glob.glob(d+'src/*.rs')+[x for x in glob.glob(d+'*.ts') if not x.endswith('.d.ts')]+glob.glob(d+'*.py'):
        src+=open(p,errors='ignore').read().split('\n')
    for i,l in enumerate(src):
        ctx=' '.join(src[max(0,i-2):i+3]).lower()
        if 'decision' not in ctx: continue
        for dc in DECISIONS:
            if re.search(r'["\']%s["\']'%dc,l): f['b_'+dc]=1
        for k in ('transient','sticky','join','lead','group','keep_reply'):
            if re.search(r'\b%s\b["\']?\s*:'%k,l): f['b_'+k]=1
    f['entry']=entry; rows.append(f)
cols=['entry']+sorted({k for r in rows for k in r if k!='entry'},key=lambda k:(k.split('_')[0],k))
w=csv.writer(sys.stdout); w.writerow(cols)
for r in rows: w.writerow([r.get(c,0) for c in cols])
