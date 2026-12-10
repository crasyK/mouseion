import json,re
P='/tmp/claude-1000/-home-mark-research/0028621d-1696-4cbf-91f5-e8e36f739eb0/scratchpad/atlas/harnesses.json'
CATS=[ # order matters: first match wins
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
d=json.load(open(P))
for o in d:
    cats={}
    for n in o['tool_names']:
        k=next((c for c,rx in CATS if re.search(rx,str(n).lower())),'other')
        cats.setdefault(k,[]).append(n)
    o['tool_categories']=cats
json.dump(d,open(P,'w'),indent=1)
from collections import Counter
c=Counter(k for o in d for k in o['tool_categories'])
for k,v in c.most_common(): print(f'{v:3} {k}')
for o in d:
    oth=o['tool_categories'].get('other')
    if oth: print(o['harness'],'other:',oth)
