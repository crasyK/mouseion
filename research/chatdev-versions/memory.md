# Memory, compaction, side calls

- **Context:** what an agent remembers is its input queue (`graph.md`): `context_window: -1` keeps every message it
  ever received plus its own earlier outputs and the assistant messages of its earlier tool loops; `0` keeps only the
  messages marked `keep` (the task from USER). Nothing is ever cut, counted or summarised: no compaction, no token
  budget. A long run grows its agents' requests without limit (the reasoning items sent back inside a tool loop add
  to that).
- **Memory stores:** ChatDev 2.0 has `memory` configs (simple/file/blackboard memories with retrieval) for agent
  nodes; ChatDev_v1 uses none.
- **Side calls:** none. Every model request is an agent node's tool loop; there are no title, summary or check
  requests. The run's log and token tracker are local files (`logs/`).
- **Across runs:** nothing; each run is a new process with a new WareHouse folder.
