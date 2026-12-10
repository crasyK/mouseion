# AIDE ML 0.2.2: memory

**Within a run:** the journal is the memory. `Journal.generate_summary()` (draft and improve requests; not debug, not
review):

```
for each good node, in journal order:
    "Design: {n.plan}\nResults: {n.analysis}\nValidation Metric: {n.metric.value}\n"
joined by "\n-------------------------------\n"
```

Only good nodes (not buggy) appear; buggy nodes and their outputs are seen only by a debug request of that node.
`analysis` is the review's `summary`; the metric is printed with Python's `str` of the float. The rebuild:
`tree.Journal.summary()`, checked against AIDE's on random journals (`world_check.py`).

**Saved:** after every step `logs/<run>/journal.json` (the whole tree), `config.yaml`, `best_solution.py`,
`tree_plot.html`; the workspace's `working/` and `submission/` files. None is read back.

**Across runs:** nothing. Each `aide` run starts with an empty journal and a new run name; no file in the home
directory, no cache, no resume.
