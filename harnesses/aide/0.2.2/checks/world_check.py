"""The ports against AIDE ML 0.2.2's own functions, in AIDE's Python (the one aide_side.py uses):

    <aide venv>/bin/python -I checks/world_check.py <tasks dir>

<tasks dir> is runs/2026-12-10-aide-rec1/make_tasks.py's output. Compares, byte for byte:
  1. world.generate (the data preview) with aide.utils.data_preview.generate on each task's workspace, prepared by
     AIDE's own prep_agent_workspace steps (copy, extract archives, clean up), input/ and an empty working/;
  2. world.extract_code / extract_text_up_to_code with aide.utils.response's on 24 reply shapes;
  3. tree.py's stdlib ports: naturaldelta (humanize 4.8.0) on 0 s to a day, trim_long_string, compile_md, the time
     line (Interpreter.run's two forms), the search policy and package shuffle against Agent.search_policy and
     Agent._prompt_environment from the same random states over a random tree, the journal summary.
Prints one line per check and ALL OK, or what fails.
"""
from __future__ import annotations

import random
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import tree  # noqa: E402
import world  # noqa: E402

import humanize  # noqa: E402
from aide.backend.utils import compile_prompt_to_md  # noqa: E402
from aide.utils import copytree, preproc_data  # noqa: E402
from aide.utils import data_preview as dp  # noqa: E402
from aide.utils import response as resp  # noqa: E402

TASKS = Path(sys.argv[1])
fails: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


# 1. data previews
for d in sorted(p for p in TASKS.iterdir() if (p / "data").is_dir()):
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "ws"
        (ws / "input").mkdir(parents=True)
        (ws / "working").mkdir()
        copytree(d / "data", ws / "input", use_symlinks=False)
        preproc_data(ws / "input")
        theirs, mine = dp.generate(ws), world.generate(ws)
        ok(f"data preview {d.name} ({len(theirs)} chars{', simple form' if 'Here is some' not in theirs else ''})",
           mine == theirs)

# 2. code extraction
SHAPES = [
    "Plan.\n\n```python\nprint('x')\n```",
    "Plan.\n```\nimport os\nprint(os.getcwd())\n```\n",
    "Plan.\n\n```python\n\n\nx=1\n\n\n```\nMore.\n```python\ny = 2\n```",
    "Plan.\n```python\nthis is not python\n```",
    "Plan.\n```python\nnot python\n```\n```python\nok = 1\n```",
    "import numpy as np\nprint(np.pi)",
    "Just words, no code.",
    "",
    "Plan.\n```python\n```",
    "Plan.\n```python   ```",
    "Plan.\n```python\n   \n```",
    "Plan.\n```python\nx = {'a':1,'b':[1,2,3]}\nprint( x )\n```",
    "Plan.\r\n```python\r\nprint('crlf')\r\n```\r\n",
    "Plan.\n```python\nname = 'x'\nprint(f'{name!r:>10}')\n```",
    "Plan.\n```python\nprint(f\"{'a' 'b'}\")\n```",
    "Plan.\n```python\nprint(f'{\"nested\"}')\n```",
    "Plan.\n```python\nprint(f'{'nested'}')\n```",
    "Plan.\n```python\nmatch x:\n    case 1:\n        pass\n```",
    "Plan.\n```python\ndef f():\n\treturn 1\n```",
    "Plan θ.\n```python\nprint('θ ü 中')\n```",
    "```python\nprint(1)\n```",
    "Plan.\n```py\nprint(1)\n```",
    "Plan.\n```python\nprint(1)",
    "Plan.\n```python\nx = 1 \\\n```",
]
for i, s in enumerate(SHAPES):
    a = (resp.extract_code(s), resp.extract_text_up_to_code(s))
    b = (world.extract_code(s), world.extract_text_up_to_code(s))
    ok(f"extract shape {i + 1}", a == b, "" if a == b else f"{a!r} vs {b!r}")
    blocks = [c for c in tree.code_blocks(s) if world.is_valid_python_script(c)]
    empty = not blocks or (len(blocks) == 1 and blocks[0].strip(" \t") == "" and "\n" not in blocks[0])
    ok(f"extract shape {i + 1}: the stdlib emptiness rule", empty == (a[0] == ""))
    ok(f"extract shape {i + 1}: text up to code (tree.py)", tree.extract_text_up_to_code(s) == a[1])

# 3. stdlib ports
values = [0, 0.4, 0.99, 1, 1.9, 2, 30, 59.9, 60, 61, 119.9, 120, 121, 599, 600, 3599, 3600, 3601, 7199, 7200, 86399]
rnd = random.Random(5)
values += [rnd.uniform(0, 86399) for _ in range(2000)]
bad = [v for v in values if tree.naturaldelta(v) != humanize.naturaldelta(v)]
ok(f"naturaldelta on {len(values)} values", not bad, f"{bad[:3]}")
for s in ["x" * 5100, "x" * 5101, "".join(chr(0x3b8 + i % 50) for i in range(12345))]:
    ok(f"trim_long_string at {len(s)}", tree.trim_long_string(s) == resp.trim_long_string(s))
for p in ["  text  ", ["a ", " b"], {"A": "x", "B": {"C": ["1", "2"], "D": ""}}, {"Task goal": "g", "Task evaluation": "e"}, ""]:
    ok(f"compile_md {str(p)[:30]!r}", tree.compile_md(p) == compile_prompt_to_md(p))
    ok(f"compile_md depth 2 {str(p)[:30]!r}", tree.compile_md(p, 2) == compile_prompt_to_md(p, 2))
for t, e in [(1.7, None), (0.2, "ValueError"), (300, "TimeoutError"), (3600, None)]:
    want = (f"TimeoutError: Execution exceeded the time limit of {humanize.naturaldelta(300)}" if e == "TimeoutError"
            else f"Execution time: {humanize.naturaldelta(t)} seconds (time limit is {humanize.naturaldelta(300)}).")
    ok(f"time line {t} {e}", tree.time_line(t, 300, e) == want)

# the search policy and the shuffle: AIDE's Agent on a random tree vs tree.py, from the same states
from omegaconf import OmegaConf  # noqa: E402

import aide.agent as agent_mod  # noqa: E402
from aide.journal import Journal, Node  # noqa: E402
from aide.utils.config import _load_cfg  # noqa: E402
from aide.utils.metric import MetricValue, WorstMetricValue  # noqa: E402

mismatch = []
for trial in range(300):
    g = random.Random(trial)
    cfg = OmegaConf.merge(_load_cfg(use_cli_args=False), OmegaConf.from_dotlist(
        [f"agent.search.num_drafts={g.randint(1, 4)}", f"agent.search.debug_prob={g.choice([0.0, 0.3, 0.5, 1.0])}",
         f"agent.search.max_debug_depth={g.randint(0, 3)}"]))
    theirs, mine = Journal(), tree.Journal()
    ids = {}
    for k in range(g.randint(0, 12)):
        parent = g.choice([None] + list(range(k))) if k else None
        buggy = g.random() < 0.4
        m = g.choice([0.1, 0.2, 0.3, 0.2])
        a = Node(code=f"c{k}", plan=f"p{k}", parent=theirs.nodes[parent] if parent is not None else None)
        a.is_buggy, a.analysis = buggy, f"a{k}"
        a.metric = WorstMetricValue() if buggy else MetricValue(m, maximize=False)
        theirs.append(a)
        b = tree.Node(code=f"c{k}", plan=f"p{k}", parent=mine.nodes[parent] if parent is not None else None)
        b.is_buggy, b.analysis = buggy, f"a{k}"
        b.metric = tree.Metric(None) if buggy else tree.Metric(m, maximize=False)
        mine.append(b)
    state = random.Random(1000 + trial).getstate()
    ag = agent_mod.Agent(task_desc="t", cfg=cfg, journal=theirs)
    random.setstate(state)
    their_node = ag.search_policy()
    their_op = "draft" if their_node is None else ("debug" if their_node.is_buggy else "improve")
    their_pk = ag._prompt_environment["Installed Packages"] if their_op == "draft" else ""
    rng = random.Random()
    rng.setstate(state)
    s = tree.Settings(num_drafts=cfg.agent.search.num_drafts, debug_prob=cfg.agent.search.debug_prob,
                      max_debug_depth=cfg.agent.search.max_debug_depth)
    my_op, my_node = tree.search_policy(mine, s, rng)
    my_pk = tree.packages(rng) if my_op == "draft" else ""
    same = (their_op == my_op and (their_node.step if their_node else None) == (my_node.step if my_node else None)
            and (not their_pk or my_pk in their_pk) and theirs.generate_summary() == mine.summary())
    if not same:
        mismatch.append(trial)
ok("search policy, package shuffle and memory on 300 random trees", not mismatch, f"trials {mismatch[:5]}")

print("ALL OK" if not fails else f"FAILED: {len(fails)}: {', '.join(fails[:10])}")
sys.exit(1 if fails else 0)
