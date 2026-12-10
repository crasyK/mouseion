"""Label changed runner blocks (category, kind, destination) by the anatomy's categories and sub-rules,
apply old->new deltas to tools/atlas/anatomy.csv (2026-12-04, hand-classified). usage: label.py ANATOMY.csv OUT.csv"""
# The private collection's entries are left out of this public copy; the full-set version is private/tools/atlas/label.py.full-set.
import json,re,csv,sys,collections
M='mechanics';H='harness'
HAND={ # (entry, name) -> label, for every unpaired block of 6+ lines (read by hand)
('codex','impl CodexHost.fn count'):('compaction',H,'spec'),
('codex','fn load_harness'):('compaction',H,'spec'),
('continue-cli','CnWire.providerId'):('wire',H,'entry'),
('continue-cli','windowOf'):('compaction',H,'spec'),
('kimi-code','KimiCompactor.count'):('compaction',H,'spec'),
('mimo-code','MimoWire.noteLayouts'):('wire',H,'entry'),
('mimo-code','MimoWire.build'):('wire',H,'entry'),
('mimo-code','usableWindow'):('compaction',H,'spec'),
('mimo-code','usableOf'):('compaction',H,'spec'),
('mimo-code','replay.rebuilt'):('replay',M,'entry'),
('mimo-code','replay.rebuildNote'):('replay',M,'entry'),
('mimo-code','MimoWire.titleBody'):('side',H,'entry'),
('mimo-code','MimoWire.writerBody'):('side',H,'spec'),
('mimo-code','stableStringify'):('loop',H,'spec'),
('minimax-code','todoState'):('loop',H,'spec'),
('minimax-code','todoReminderOf'):('loop',H,'spec'),
('minimax-code','todoSections'):('loop',H,'entry'),
('minimax-code','todoReminder'):('loop',H,'spec'),
('minimax-code','Replayer.exchange'):('replay',M,'library'),
('minimax-code','cutDecision'):('loop',H,'entry'),
('minimax-code','compactWhen'):('compaction',H,'spec'),
('minimax-code','summaryText'):('compaction',H,'entry'),
('minimax-code','checkpointReply'):('compaction',H,'entry'),
('minimax-code','replay.noticeDecision'):('loop',H,'spec'),
('mistral-vibe','Replay.tokens'):('compaction',H,'spec'),
('opencode','OpenCodeCompactor.count'):('compaction',H,'spec'),
('pi','PiCompactor.count'):('compaction',H,'spec'),
('pi','findCutPoint'):('compaction',H,'spec'),
('qwen-code','QwenCompactor.count'):('compaction',H,'spec'),
('qwen-code','agentHistory'):('side',H,'spec'),
('cline','ClineRules.prepare'):('tools',H,'entry'),
('cline','ClineRules.loopStops'):('loop',H,'spec'),
('cline','ClineRules.replyWithCalls'):('loop',H,'spec'),
('cline','ClineRules.afterTool'):('loop',H,'spec'),
('cline','sortKeys'):('loop',H,'spec'),('cline','signature'):('loop',H,'spec'),
('cline','batchEndDecision'):('loop',H,'spec'),('cline','ClineRules'):('loop',H,'spec'),
('cline','replyDecision'):('loop',H,'spec'),
('codex','impl CodexHost.fn codex_compact.stmt for m in &context[last_as'):('compaction',H,'spec'),
('fx','BatchRules'):('loop',H,'spec'),
('swe-agent','Timeouts'):('loop',H,'spec'),('swe-agent','submitted_hook'):('loop',H,'spec'),
('mimo-code','MimoWire'):('wire',H,'entry'),('mimo-code','chatMessages'):('wire',H,'entry'),
('mimo-code','loopStreak'):('loop',H,'spec'),
('opencode','OpenCodeCompactor.handle'):('compaction',H,'spec'),
('mistral-vibe','Replay.compact'):('compaction',H,'spec'),
('continue-cli','replay.compactDecision'):('compaction',H,'spec'),
('minimax-code','replay.compactDecision'):('compaction',H,'spec'),
('minimax-code','replay.replyDecision'):('loop',H,'entry'),
('code-puppy','map_messages'):('wire',H,'entry'),
('codex','impl Host.fn model'):('host',H,'library'),
('kimi-code','makeHost'):('replay',M,'library'),
('kilo','replay.expr:rep.add(token(tally.problems, '):('report',M,'library'),
}
def rule(e,f,n):
    for (he,hn),lab in HAND.items():
        if he==e and (n==hn or n.startswith(hn+'.')): return lab
    base=f.split('/')[-1]; low=n.lower()
    if base=='live.rs' or low.startswith('live') or '.live' in low or 'liveoracle' in low: return ('live',M,'library')
    if n in('import','(tail)','comment') or low.startswith('use ') or low.startswith('import'): return ('glue',M,'entry')
    if re.search(r'\bmain\b|trystatement|__main__|shell_out|^load$|^=|^const |^static |args|usage|flag',low): return ('glue',M,'library')
    if 'with_attempts' in low or 'retry' in low: return ('retry',H,'library')
    if base=='count.ts': return ('compaction',H,'spec')
    if re.search(r'compact|summar|cut|threshold|window|tokens?\b|count',low): return ('compaction',H,'spec')
    if re.search(r'todo|remind|notice|nudge',low): return ('loop',H,'spec')
    if re.search(r'loop|streak|repeat|guard|\bend|finish|submit|batch',low): return ('loop',H,'spec')
    if re.search(r'decision|reply|check',low): return ('loop',H,'entry')
    if re.search(r'title|writer|checkpoint|extract|memory',low): return ('side',H,'entry')
    if base=='replay.rs' or re.search(r'replay|take|pending|rec\b|queue|read|exchange|answer',low): return ('replay',M,'library')
    if base.startswith('wire'): return ('stream',H,'entry') if re.search(r'parse|stream|sse|engine|fausth',low) else ('wire',H,'entry')
    if base.startswith(('tools','rules','repair','coerce')): return ('tools',H,'entry')
    if base=='host.rs' or 'host' in low or 'values' in low: return ('host',H,'library')
    if base.startswith('compaction'): return ('compaction',H,'spec')
    return ('glue',M,'entry')
p=json.load(open('pairs.json'))
delta=collections.Counter(); log=[]
for (e,f,n),v in p['paired']:
    lab=rule(e,f,n); delta[(e,)+lab]+=v; log.append((e,f,n,v,)+lab)
for b in p['ua']:
    lab=rule(b['entry'],b['file'],b['name']); delta[(b['entry'],)+lab]+=b['lines']; log.append((b['entry'],b['file'],b['name'],b['lines'])+lab)
for b in p['ur']:
    lab=rule(b['entry'],b['file'],b['name']); delta[(b['entry'],)+lab]-=b['lines']; log.append((b['entry'],b['file'],b['name'],-b['lines'])+lab)
csv.writer(open('delta_log.csv','w')).writerows([('entry','file','block','lines','category','kind','destination')]+log)
# map display names
old=list(csv.DictReader(open(sys.argv[1])))
slug=lambda s:s.lower().replace(' ','-')
names={}
for r in old: names[slug(r['entry'])]=r['entry']
names.update({'prime-agent':'Prime Agent'})
tab=collections.Counter()
for r in old: tab[(r['entry'],r['category'],r['kind'],r['destination'])]+=int(r['lines'])
miss=set()
for (e,c,k,d),v in delta.items():
    if e not in names: miss.add(e); continue
    tab[(names[e],c,k,d)]+=v
assert not miss,miss
print('before folding:',[(k,v) for k,v in tab.items() if v<0])
for key in [k for k in tab if tab[k]<0]:
    sibs=[k for k in tab if k[:3]==key[:3] and k!=key] or [k for k in tab if k[0]==key[0] and k[2]==key[2] and k!=key]; sib=max(sibs,key=lambda k:tab[k]); tab[sib]+=tab[key]; tab[key]=0
neg=[(k,v) for k,v in tab.items() if v<0]
w=csv.writer(open(sys.argv[2],'w')); w.writerow(['entry','category','kind','destination','lines'])
for key in sorted(tab):
    if tab[key]: w.writerow(list(key)+[tab[key]])
print('negative cells (rule mislabel vs hand data):',neg)
print('total',sum(tab.values()))
