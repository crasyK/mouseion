"""Study Q1 for the 19 specialized entries (addendum, 2026-12-10; round S3 added the same day), with the coding study's method (docs/study/q1-q3.md).
usage (mouseion root): python3 tools/atlas/anatomy/blocks.py ROOT blocks.json   # ROOT/harnesses holds only the specialized entries
                       python3 tools/atlas/q1_specialized.py blocks.json
Writes tools/atlas/anatomy-specialized.csv (entry, category, kind, destination, lines),
tools/atlas/anatomy/specialized-blocks.csv (every block with its label and whether it was hand-labelled),
tools/atlas/q1_shares_specialized.csv (q1_shares.csv's columns plus `set`) and tools/atlas/q1_shares_all.csv (53 rows)."""
# The private collection's entries are left out of this public copy; the full-set version is private/tools/atlas/q1_specialized.py.full-set.
import csv,glob,json,re,sys,os,collections
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'anatomy'))
from hand_specialized import HAND
M='mechanics';H='harness'
NAMES={'aide':'AIDE','browser-use':'browser-use','pine':'pine','open-deep-research':'Open Deep Research','nod':'Nod',
 'pr-agent':'PR-Agent','little-coder':'little-coder','vanna':'Vanna','agentlab':'AgentLab','stagehand':'Stagehand',
 'gpt-researcher':'GPT-Researcher','storm':'STORM','dr-tulu2':'DR Tulu 2','chatdev':'ChatDev','prospero':'Prospero',
 'rd-agent':'R&D-Agent','deerflow':'DeerFlow','dbgpt':'DB-GPT'}
def rule(e,f,n):
    """label.py's rule (docs/runner-anatomy.md categories), for the blocks no hand label names (mostly under 6 lines)."""
    base=f.split('/')[-1]; low=n.lower()
    if low.startswith('live') or '.live' in low or 'stub' in low: return ('live',M,'library')
    if n in('import','(tail)','comment') or low.startswith('use ') or low.startswith('import') or low.startswith('expr:'): return ('glue',M,'entry')
    if re.search(r'\bmain\b|trystatement|__main__|shell_out|^load$|usage|flag|argv|parse_args',low): return ('glue',M,'library')
    if 'with_attempts' in low or 'retry' in low or 'backoff' in low: return ('retry',H,'library')
    if re.search(r'compact|summar|threshold|window|truncat',low): return ('compaction',H,'spec')
    if re.search(r'replay|recorded|recording|take|pending|\brec\b|queue|exchange|verdict|compare|report',low): return ('replay',M,'library')
    if re.search(r'todo|remind|notice|nudge',low): return ('loop',H,'spec')
    if re.search(r'loop|streak|repeat|guard|\bend|finish|submit|step|turn|tree|node|graph|stage|phase|select|search|plan',low): return ('loop',H,'entry')
    if re.search(r'decision|reply|check|parse',low): return ('loop',H,'entry')
    if re.search(r'title|judge|side|memory|extract',low): return ('side',H,'entry')
    if base.startswith('wire'): return ('stream',H,'entry') if re.search(r'parse|stream|sse|engine|fausth|chunk|delta',low) else ('wire',H,'entry')
    if base.startswith(('tools','world','prdiff','texts','pai')): return ('tools',H,'entry')
    if 'host' in low or 'values' in low or 'env' in low: return ('host',H,'library')
    return ('glue',M,'entry')
def label(b):
    for e,fre,nre,lab in HAND:
        if e in('*',b['entry']) and re.fullmatch(fre,b['file']) and re.search(nre,b['name']): return lab,'hand'
    return rule(b['entry'],b['file'],b['name']),'rule'
def loc(p): return sum(1 for l in open(p,errors='ignore') if l.strip())
def struct(path):
    """Structure lines: every YAML block scalar folded into its key's line (reproduces q1_shares.csv's column)."""
    n=0; blk=None
    for raw in open(path,errors='ignore'):
        line=raw.rstrip('\n')
        if not line.strip(): continue
        ind=len(line)-len(line.lstrip(' '))
        if blk is not None:
            if ind>blk: continue
            blk=None
        n+=1; s=line.split(' #')[0].rstrip()
        if re.search(r'(:|-)\s*[|>][+-]?\d*$',s) or re.search(r'^\s*[|>][+-]?$',s): blk=ind
    return n
def included(d):
    """Non-empty lines of files the top-level YAML pulls in with $include (parts/, tools/, nodes/): a sensitivity figure."""
    seen=set(); n=0
    for y in glob.glob(d+'*.yaml'):
        for m in re.findall(r'\$include:\s*([^\s}]+)',open(y).read()):
            p=os.path.normpath(os.path.join(d,m))
            if os.path.dirname(p)!=os.path.normpath(d) and p not in seen and os.path.exists(p): seen.add(p); n+=loc(p)
    return n
blocks=json.load(open(sys.argv[1]))
tab=collections.Counter(); rows=[]
for b in blocks:
    (c,k,dst),how=label(b); tab[(b['entry'],c,k,dst)]+=b['lines']
    rows.append([b['entry'],b['file'],b['name'],b['lines'],c,k,dst,how])
csv.writer(open('tools/atlas/anatomy/specialized-blocks.csv','w')).writerows([['entry','file','block','lines','category','kind','destination','label']]+rows)
w=csv.writer(open('tools/atlas/anatomy-specialized.csv','w')); w.writerow(['entry','category','kind','destination','lines'])
for key in sorted(tab): w.writerow([NAMES[key[0]]]+list(key[1:])+[tab[key]])
cols=['set','entry','fausth_lines','runner_lines','own_behaviour_b','harness_spec','harness_library','mechanics_c','share_b','share_all_harness','fausth_structure_lines','fausth_text_lines','share_b_vs_structure','fausth_included_lines','share_b_with_included']
out=[]
for slug in NAMES:
    d=glob.glob(f'harnesses/{slug}/*/')[0]
    ys=glob.glob(d+'*.yaml')+glob.glob(d+'*.yml')
    a=sum(loc(f) for f in ys); st=sum(struct(f) for f in ys); inc=included(d)
    g=lambda f: sum(v for (e,c,k,dd),v in tab.items() if e==slug and f(c,k,dd))
    b=g(lambda c,k,dd:k==H and dd=='entry'); sp=g(lambda c,k,dd:k==H and dd=='spec'); li=g(lambda c,k,dd:k==H and dd=='library'); mc=g(lambda c,k,dd:k==M)
    out.append(['specialized',NAMES[slug],a,b+sp+li+mc,b,sp,li,mc,round(b/(a+b),3),round((b+sp+li)/(a+b+sp+li),3),st,a-st,round(b/(st+b),3),inc,round(b/(a+inc+b),3)])
csv.writer(open('tools/atlas/q1_shares_specialized.csv','w')).writerows([cols]+out)
allrows=[]
for r in csv.DictReader(open('tools/atlas/q1_shares.csv')):
    allrows.append(['coding',r['entry'],r['fausth_lines'],r['runner_lines'],r['own_behaviour_b'],r['harness_spec'],r['harness_library'],r['mechanics_c'],r['share_b'],r['share_all_harness'],r['fausth_structure_lines'],r['fausth_text_lines'],r['share_b_vs_structure']])
csv.writer(open('tools/atlas/q1_shares_all.csv','w')).writerows([cols[:13]]+allrows+[x[:13] for x in out])
for x in out: print(x)
