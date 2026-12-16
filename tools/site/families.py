"""Sort every intervention (hook or built-in mechanism) of a harness into a family by purpose.

The verbs (add, cut, steer, ...) say what is done; the families say why. Rules are keyword heuristics over the
junction, verb and name of each item from Scene.interventions (rows exported by hooks.js); check by hand.
"""
import json, re, sys, collections

FAMILIES = [  # id, label, octicon, question it answers
    ('squeeze',  'Squeeze context',    'archive',      'keeps the conversation inside the window (compaction, pruning, summaries)'),
    ('inject',   'Inject context',     'pin',          'adds standing facts: environment, date, instructions, skills, permissions'),
    ('remind',   'Remind / nudge',     'bell',         'adds a reminder when something is off: stale todo, budget, no tool used'),
    ('rerender', 'Re-render the task', 'sync',         'rebuilds the prompt each step from a template (program-driven harnesses)'),
    ('repair',   'Repair the call',    'tools',        'fixes a malformed tool call: JSON, types, names, aliases'),
    ('guard',    'Guard the call',     'shield',       'drops or blocks a call: malformed, policy, write guard, call budget'),
    ('reask',    'Re-ask the model',   'redo',         'sends the model back after an empty, cut-off or badly formatted reply'),
    ('loop',     'Catch loops',        'iterations',   'notices repeats, streaks of failures, no progress; nudges or ends'),
    ('limit',    'Enforce limits',     'hourglass',    'ends on step, time, cost, recursion or context limits'),
    ('fallback', 'Fall back',          'arrow-switch', 'switches model, API or tool mode when one fails'),
    ('trim',     'Trim results',       'filter',       'shortens tool output: truncate, head/tail, save to file'),
    ('annotate', 'Annotate results',   'tag',          'adds meta to results: exit codes, placeholders, edit feedback'),
    ('finish',   'Check the finish',   'goal',         'decides about the end: completion checks, keep going, submitted markers'),
    ('spawn',    'Spawn a helper',     'repo-forked',  'starts another model run: titles, briefs, memory extraction, sub-agents'),
]

def family(at, verb, what):
    w = what.lower()
    has = lambda p: re.search(p, w)
    if verb == 'spawn': return 'spawn'
    if at == 'in':
        if verb == 'cut' or has(r'compact|summar|overflow|context$'): return 'squeeze'
        if verb == 'add': return 'remind' if has(r'nudge|stale|budget|streak|remind|loop|notice|periodic|long reasoning|quality|leftover|uncommitted|file changed|goal|plan mode|background|turn-start|steps') else 'inject'
        if verb == 'rewrite': return 'rerender'
        if has(r'loop|mistake|malformed|stuck'): return 'loop'
        if has(r'submitted'): return 'finish'
        if verb == 'steer': return 'rerender' if has(r'step|node|predict|pre\d') else 'remind'
        return 'rerender'
    if at == 'call':
        return 'guard' if verb == 'block' else 'repair'
    if at == 'reply':
        if has(r'fallback'): return 'fallback'
        if has(r'same call|repeat|streak|alternating|monologue|no progress|attempt loop|loop|stuck|mistake'): return 'loop'
        if has(r'step limit|total time|cost|timeout|recursion|output-limit|overflow|single reply|turn-end|length cutoff$|budget'): return 'limit'
        if has(r'marker|environment done|abstain|drtulu_stop|exit'): return 'finish'
        if verb == 'cut': return 'squeeze'
        return 'reask'
    if at == 'result':
        if verb == 'cut': return 'trim'
        if verb == 'end': return 'limit' if has(r'timeout') else 'finish'
        return 'annotate'
    if at == 'end':
        return 'squeeze' if verb == 'cut' else 'finish'
    return 'other'

if __name__ == '__main__':
    rows = json.load(open(sys.argv[1]))
    per = collections.defaultdict(lambda: [0, set(), collections.Counter()])
    out = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    for h, at, verb, what, src, _ in rows:
        f = family(at, verb, what); per[f][0] += 1; per[f][1].add(h); per[f][2][re.sub(r'^hook ', '', what).split(' (')[0]] += 1
        out[h][at][f] += 1
    for fid, label, icon, q in FAMILIES:
        n, hs, ex = per[fid]
        print(f'{label:20} {n:4} items {len(hs):3} harnesses  e.g. ' + ', '.join(k for k, _ in ex.most_common(5)))
    print('other', per['other'][0])
    if len(sys.argv) > 2: json.dump({h: {a: dict(c) for a, c in v.items()} for h, v in out.items()}, open(sys.argv[2], 'w'))
