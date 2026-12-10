"""Atlas datasets for all 53 entries (34 coding, 19 specialized), 2026-12-10, Fausth 0.7.6.

Run from the mouseion root: python3 tools/atlas/build_all.py
Entries come from the tree (entries.py): this repo's, plus private/'s when it is checked out (then the datasets
are written into private/tools/atlas/, the full set; MOUSEION_ATLAS_PUBLIC=1 keeps to this repo). Writes into OUT: harnesses.csv, sizes.csv, tool_categories.csv, requests.csv, similarity.csv
(the dashboard's datasets of the same names). Measures as extract.py / extra.py / cats.py / sizes.py (2026-12-03),
from each entry's rec1 manifest (compaction runs only counted, in `compaction_recordings`), with two changes:
- Fausth lines count every harness YAML in the entry folder and its subfolders (parts/, nodes/, agents/) plus the
  JSON files those YAMLs $include (tools/*.json); before, only the folder's top level counted (only Code Puppy's
  agents/*.yaml were missed). ChatDev_v1.yaml (ChatDev's own workflow file, as released) is not a Fausth file.
- `tasks_solved` (Terminal-Bench reward over 10 tasks) is carried over for the 34 coding entries from the old
  harnesses.csv (its rewards came from the session's verdict files); the specialized entries' task sets have no
  comparable reward and stay empty.
Historic size columns (runner on 0.7.2, after library phase 1) are carried over from the old sizes.csv.
"""
import csv, glob, itertools, json, os, re, statistics as st, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import entries as E  # noqa: E402

M = str(E.ROOT)
A = str(E.OUT) + '/' if (E.OUT / 'harnesses.csv').exists() else str(E.PUBLIC_OUT) + '/'  # old values carried over

SPEC = '0.7.6'
PRIV = E.PRIV
ROUND = {'pi': 1, 'hermes': 1, 'mini-swe-agent': 1, 'opencode': 1, 'kimi-code': 2, 'qwen-code': 2, 'codex': 2, 'openclaw': 2, 'fx': 3, 'dsh': 3, 'gemini-cli': 4, 'cline': 4, 'aider': 4, 'openhands-sdk': 4,
         'kilo': 5, 'mimo-code': 5, 'omp': 5, 'prime-agent': 5, 'goose': 5, 'swe-agent': 7, 'mistral-vibe': 7, 'minimax-code': 7,
         'trae-agent': 8, 'code-puppy': 8, 'continue-cli': 8}
# Specialized: (display name, round label, category, task set, model route)
SPECIAL = {
    'aide': ('AIDE', 'S1', 'ML engineering', 'tabular ML tasks (scikit-learn datasets)', 'KIT smoke, OpenRouter tasks'),
    'browser-use': ('browser-use', 'S1', 'browser', 'MiniWoB++ pages', 'KIT smoke, OpenRouter tasks'),
    'pine': ('pine', 'S1', 'event assistant', 'scripted event scenarios', 'KIT smoke, OpenRouter tasks'),
    'open-deep-research': ('Open Deep Research', 'S1', 'deep research', 'BrowseComp-Plus', 'KIT smoke, OpenRouter tasks'),
    'nod': ('Nod', 'S2', 'assistant', "Nod's capability-eval errands", 'OpenRouter'),
    'pr-agent': ('PR-Agent', 'S2', 'code review', 'SWE-PRBench', 'OpenRouter'),
    'little-coder': ('little-coder', 'S2', 'coding', 'Terminal-Bench 2.1', 'OpenRouter'),
    'vanna': ('Vanna', 'S2', 'data / SQL', 'BIRD dev (SQLite)', 'OpenRouter'),
    'agentlab': ('AgentLab', 'S2', 'browser', 'MiniWoB++ (BrowserGym)', 'OpenRouter'),
    'stagehand': ('Stagehand', 'S2', 'browser', 'MiniWoB++ and local web pages', 'OpenRouter'),
    'gpt-researcher': ('GPT-Researcher', 'S2', 'deep research', 'BrowseComp-Plus', 'OpenRouter'),
    'storm': ('STORM', 'S2', 'deep research', 'FreshWiki topics', 'OpenRouter'),
    'dr-tulu2': ('DR Tulu 2', 'S2', 'deep research', 'BrowseComp-Plus', 'OpenRouter'),
    'chatdev': ('ChatDev', 'S2', 'multi-agent', 'small CLI programs', 'OpenRouter'),
    'prospero': ('Prospero', 'S2', 'coding', 'Terminal-Bench 2.1', 'OpenRouter'),
    'rd-agent': ('R&D-Agent', 'S3', 'ML engineering', 'tabular ML tasks (scikit-learn datasets)', 'OpenRouter'),
    'deerflow': ('DeerFlow', 'S3', 'deep research', 'BrowseComp-Plus', 'OpenRouter'),
    'dbgpt': ('DB-GPT', 'S3', 'data / SQL', 'BIRD dev (SQLite)', 'OpenRouter'),
}
DISP = {'pi': 'pi', 'hermes': 'Hermes', 'mini-swe-agent': 'mini-swe-agent', 'opencode': 'OpenCode', 'kimi-code': 'Kimi Code',
        'qwen-code': 'Qwen Code', 'codex': 'Codex', 'openclaw': 'OpenClaw', 'fx': 'fx', 'dsh': 'dsh', 'gemini-cli': 'Gemini CLI', 'cline': 'Cline', 'aider': 'Aider', 'openhands-sdk': 'OpenHands SDK',
        'kilo': 'Kilo', 'mimo-code': 'MiMo Code', 'omp': 'omp', 'prime-agent': 'Prime Agent', 'goose': 'Goose',
        'swe-agent': 'SWE-agent', 'mistral-vibe': 'Mistral Vibe', 'minimax-code': 'MiniMax Code',
        'trae-agent': 'Trae Agent', 'code-puppy': 'Code Puppy', 'continue-cli': 'Continue CLI'}
_meta = E.meta()  # private entries' display names, rounds and specialized rows (private/tools/atlas/meta.json)
ROUND.update(_meta.get('round', {}))
SPECIAL.update({k: tuple(v) for k, v in _meta.get('special', {}).items()})
DISP.update(_meta.get('display', {}))
PROPRIETARY = set(_meta.get('proprietary', []))  # the closed originals (the private set also keeps borderline ones)
DISP.update({k: v[0] for k, v in SPECIAL.items()})
NOT_FAUSTH = {'chatdev': {'ChatDev_v1.yaml'}}
SKIP_DIRS = {'checks', 'target', 'vendor', 'data', 'node_modules', '__pycache__', 'skills'}
API = {'chat': 'Chat Completions', 'responses': 'Responses', 'anthropic': 'Anthropic Messages', 'gemini': 'Gemini'}


# ---- request parsing (extract.py) ----
def text(c):
    if isinstance(c, str): return c
    if isinstance(c, list): return ''.join(text(x.get('text') if isinstance(x, dict) and 'text' in x else (x.get('content') if isinstance(x, dict) else x)) for x in c)
    if isinstance(c, dict): return text(c.get('text') or c.get('content') or '')
    return ''


def parse(b, path):
    """-> wire, system chars, tools, context chars, n messages, system text"""
    tools = b.get('tools') or []
    tools = [f for t in tools for f in (t.get('tools') if isinstance(t, dict) and t.get('type') == 'namespace' else [t])]
    if 'generatecontent' in path.lower():
        s = text((b.get('systemInstruction') or {}).get('parts', []))
        tl = [f for t in tools for f in t.get('functionDeclarations', [])] or tools
        return 'gemini', len(s), tl, sum(len(text(c.get('parts', []))) for c in b.get('contents', [])), len(b.get('contents', [])), s
    if 'messages' in b and 'system' in b and '/messages' in path:
        s = text(b['system'])
        return 'anthropic', len(s), tools, sum(len(text(m.get('content'))) for m in b['messages']), len(b['messages']), s
    if 'input' in b and isinstance(b['input'], list):
        s = b.get('instructions') or ''; ctx = 0; lead = True
        for it in b['input']:
            if not isinstance(it, dict): ctx += len(str(it)); continue
            t = text(it.get('content'))
            if lead and it.get('role') in ('system', 'developer'): s += t
            else: lead = False; ctx += len(t)
        return 'responses', len(s), tools, ctx, len(b['input']), s
    if 'messages' in b:
        s = ''; ctx = 0; lead = True
        for m in b['messages']:
            if not isinstance(m, dict): continue
            t = text(m.get('content'))
            if lead and m.get('role') in ('system', 'developer'): s += t
            else: lead = False; ctx += len(t)
        return 'chat', len(s), tools, ctx, len(b['messages']), s
    return None


def loc(p):
    try: return sum(1 for l in open(p, errors='ignore') if l.strip())
    except Exception: return 0


# ---- sizes (sizes.py, Fausth files recursive) ----
LIB = {'py': 'lib/py/mouseion_lib/{}.py', 'ts': 'lib/ts/src/{}.ts', 'rs': 'lib/rs/src/{}.rs'}


def fausth_files(h, d):
    ys = []
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        ys += [os.path.join(root, f) for f in files if f.endswith(('.yaml', '.yml')) and f not in NOT_FAUSTH.get(h, ())]
    inc = set()
    for y in ys:
        for m in re.findall(r'\$include:\s*([^\s,}]+\.json)', open(y, errors='ignore').read()):
            p = os.path.normpath(os.path.join(os.path.dirname(y), m))
            if os.path.exists(p): inc.add(p)
    return sorted(ys), sorted(inc)


def sizes(h, d):
    ys, inc = fausth_files(h, d)
    rs = glob.glob(d + '/src/*.rs'); ts = [f for f in glob.glob(d + '/*.ts') if not f.endswith('.d.ts')]; py = glob.glob(d + '/*.py')
    lang = 'rs' if rs else 'ts' if ts else 'py'
    files = {'rs': rs, 'ts': ts, 'py': py}[lang]
    src = ''.join(open(f, errors='ignore').read() for f in files)
    mods = set()
    if lang == 'py':
        mods |= set(re.findall(r'mouseion_lib\.([a-z_]+)', src))
        for g in re.findall(r'from mouseion_lib import ([a-z_, ]+(?: as [a-z_]+)?(?:, [a-z_]+(?: as [a-z_]+)?)*)', src):
            mods |= {x.strip().split(' ')[0] for x in g.split(',')}
    elif lang == 'ts': mods = set(re.findall(r'(?:lib/ts/src/|#lib/)([a-z_]+)', src))
    else: mods = set(re.findall(r'mouseion_lib::([a-z_]+)', src))
    mods = {m for m in mods if os.path.exists(M + '/' + LIB[lang].format(m))}
    return dict(language={'py': 'Python', 'ts': 'TypeScript', 'rs': 'Rust'}[lang],
                fausth_files=len(ys) + len(inc), fausth_lines=sum(loc(f) for f in ys) + sum(loc(f) for f in inc),
                runner_files=len(files), runner_lines=sum(loc(f) for f in files),
                library_lines=sum(loc(M + '/' + LIB[lang].format(m)) for m in mods), library_modules=' '.join(sorted(mods)))


# ---- old values carried over ----
old_h = {r['harness']: r for r in csv.DictReader(open(A + 'harnesses.csv'))}
old_s = {r['harness']: r for r in csv.DictReader(open(A + 'sizes.csv'))}

# ---- manifests ----
rec1, comp = {}, Counter()
for mf in E.manifests():
    d = json.load(open(mf)); h, v = d['entry'].split('/')
    if mf.split('/')[-2].endswith('-rec1'):
        assert h not in rec1, h; rec1[h] = (v, d)
    else:
        comp[h] += len(d['recordings'])
assert set(rec1) == set(E.entries()), sorted(set(E.entries()) ^ set(rec1))

H, SZ, TC, RQ, PROMPTS = [], [], [], [], {}
CATS = [  # cats.py, first match wins
    ('tool search / MCP', r'tool_search|search_tool|tool_call|tool_describe|use_tool|^mcp|capability_search|toolsearch|mcp_'),
    ('subagents', r'agent|swarm|delegate|^task$|actor|^fork|session'),
    ('skills', r'skill'),
    ('ask the user', r'question|ask|request_user_input|send_message'),
    ('memory', r'memory|recall|scratchpad|history'),
    ('scheduling / background', r'cron|schedule|wakeup|background|^job|monitor|^wait|process|_bash$|^read_bash|stop_bash|list_bash|output|kill|interrupt|write_stdin|heartbeat|snooze'),
    ('plans / todos / goals', r'todo|task_tracker|checklist|plan|steps|goal|sequentialthinking|topic|update_steps|board_|progress|manage_task|^task_'),
    ('web', r'web|fetch|url|browser|sourcegraph|download'),
    ('shell / code exec', r'bash|shell|exec|terminal|run_command|run_shell|run_terminal|python_repl|^eval$|commands|run_typescript|js$|^execute'),
    ('edit', r'edit|replace|patch|str_replace|snippet|undo'),
    ('search files', r'grep|glob|search|list|^ls$|tree|find|lsp|dir|analyze'),
    ('read', r'read|view|open|scroll|image|vision'),
    ('write / create', r'write|create|delete'),
    ('finish', r'submit|finish|done|exit|work_stop'),
]

for h in sorted(rec1, key=lambda k: (k in SPECIAL, ROUND.get(k, 9), DISP[k].lower())):
    v, man = rec1[h]
    name = DISP[h]
    recs = [r['recording'] for r in man['recordings']]
    per, mains, maxreq = [], [], 0
    tot = withtools = without = other = 0
    firsttool = None
    for r in recs:
        try: lines = [json.loads(l) for l in open(E.recording(r))]
        except Exception as e: print('unreadable', r, e, file=sys.stderr); continue
        posts = [l for l in lines if l.get('method', 'POST') == 'POST' and l.get('req_text')]
        per.append(len(posts))
        best = firstany = None
        for p in posts:
            tot += 1
            try: b = json.loads(p['req_text'])
            except Exception: other += 1; continue
            path = p.get('url_path') or p.get('path') or ''
            maxreq = max(maxreq, len(p['req_text'].encode()))
            x = parse(b, path)
            if not x: other += 1; continue
            if x[2]: withtools += 1
            else: without += 1
            if firsttool is None and x[2]: firsttool = x
            if firstany is None: firstany = (p, x)
            if best is None or len(json.dumps(x[2])) > len(json.dumps(best[1][2])): best = (p, x)
        if best: mains.append(best)
    p, x = mains[0]
    wire, sysc, tools, ctx, nm, _ = x
    PROMPTS[name] = (firsttool or x)[5]
    tb = json.dumps(tools, ensure_ascii=False).encode()
    names = [(t.get('function') or t).get('name') or t.get('name') for t in tools if isinstance(t, dict)]
    cats = Counter(next((c for c, rx in CATS if re.search(rx, str(n).lower())), 'other') for n in names)
    for c in [c for c, _ in CATS] + ['other']: TC.append(dict(harness=name, category=c, tools=cats.get(c, 0)))  # full grid, as before
    sp = SPECIAL.get(h)
    o = old_h.get(name)
    if o:  # check the method against the 2026-12-03 extraction
        for k, new in (('system_prompt_chars', sysc), ('tools', len(tools)), ('largest_request_bytes', maxreq)):
            if str(new) != o[k]: print(f'note: {name} {k} {o[k]} -> {new}', file=sys.stderr)
    ex = Counter(r.get('expect') for r in man['recordings'])
    exw = Counter(r.get('expect_wire') for r in man['recordings'])
    sz = sizes(h, str(E.entry_dir(h, v)))
    H.append(dict(harness=name, version=v, round=sp[1] if sp else ROUND[h], category=sp[2] if sp else 'coding',
                  group='specialized' if sp else 'coding', license='proprietary' if h in PROPRIETARY else 'open',
                  api=API[wire], runner=sz['language'], task_set=sp[3] if sp else 'Terminal-Bench 2.1',
                  model_route=sp[4] if sp else 'KIT', spec=SPEC,
                  system_prompt_chars=sysc, tools=len(tools), tool_schema_bytes=len(tb), first_request_bytes=len(p['req_text'].encode()),
                  largest_request_bytes=maxreq, requests_per_task=round(st.mean(per), 1),
                  fausth_lines=sz['fausth_lines'], runner_lines=sz['runner_lines'], library_lines=sz['library_lines'],
                  recordings=len(recs), token_identical=ex['TOKEN-IDENTICAL'],
                  token_identical_as_far_as_recorded=ex['TOKEN-IDENTICAL AS FAR AS RECORDED'],
                  wire_checked=sum(n for k, n in exw.items() if k), wire_identical=exw['WIRE-IDENTICAL'],
                  compaction_recordings=comp[h], tasks_solved=o['tasks_solved'] if o else ''))
    os_ = old_s.get(name, {})
    SZ.append(dict(harness=name, runner=sz['language'], category=H[-1]['category'], group=H[-1]['group'],
                   fausth_files=sz['fausth_files'], fausth_lines=sz['fausth_lines'], runner_files=sz['runner_files'],
                   runner_lines=sz['runner_lines'], library_lines=sz['library_lines'], library_modules=sz['library_modules'],
                   runner_lines_lib1=os_.get('runner_lines_lib1', ''), library_lines_lib1=os_.get('library_lines_lib1', ''),
                   runner_lines_0_7_2=os_.get('runner_lines_0_7_2', ''), fausth_lines_0_7_2=os_.get('fausth_lines_0_7_2', '')))
    n = len(recs)
    RQ.append(dict(harness=name, requests=tot, with_tools=withtools, without_tools=without, other_endpoints=other,
                   per_run=round(tot / n, 1), main_per_run=round(withtools / n, 1), side_per_run=round((without + other) / n, 1)))


def write(fn, rows):
    with open(E.output(fn), 'w', newline='') as f:
        w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)


write('harnesses.csv', H); write('sizes.csv', SZ); write('tool_categories.csv', TC); write('requests.csv', RQ)


def sh(s, k=5):
    t = re.findall(r'\w+', s.lower()); return {' '.join(t[i:i + k]) for i in range(max(0, len(t) - k + 1))}


S = {h: sh(p) for h, p in PROMPTS.items()}
sim = []
for a, b in itertools.combinations(sorted(S), 2):
    sim.append(dict(harness_a=a, harness_b=b, shared_phrases_pct=round(100 * len(S[a] & S[b]) / len(S[a] | S[b]), 1) if S[a] and S[b] else 0))
write('similarity.csv', sim)

tot = sum(r['recordings'] for r in H) + sum(comp.values())
print(f"{len(H)} entries; rec1 recordings {sum(r['recordings'] for r in H)}, compaction {sum(comp.values())}, total {tot}")
for r in H:
    print(f"{r['harness']:20} {r['category']:16} {r['api']:18} sys={r['system_prompt_chars']:6} tools={r['tools']:3} "
          f"F={r['fausth_lines']:5} R={r['runner_lines']:5} L={r['library_lines']:5} rec={r['recordings']} tok={r['token_identical']}+{r['token_identical_as_far_as_recorded']} "
          f"wire={r['wire_identical']}/{r['wire_checked']} req={r['requests_per_task']}")
