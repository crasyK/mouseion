# The scheduler (workflow/graph.py, workflow/executor/, runtime/edge/)

What `harnesses/chatdev/2.2.0/graph.py` ports. ChatDev runs one workflow per process: `GraphManager` builds the
graph, `GraphExecutor.execute` runs it.

## Structure

- **Edges** are the file's `edges`, merged per (from, to); each has `trigger` (default true), `condition` (default
  `true`; `keyword` conditions test the source's output text for any of `any` and none of `none`, case-sensitive),
  `carry_data` (default true), `keep_message` (false), `clear_context`, `clear_kept_context`, and no `process` in
  ChatDev_v1.
- **Start** nodes (`start:` in the file: USER, Coding Phase Prompt for Assistant) get the task as a user message
  (`source: TASK`) and are triggered. **End** (`end:`) is FINAL, whose last output is the result.
- **Cycles:** Tarjan's strongly connected components over the nodes in file order, successors in edge order; every
  component of more than one node is a cycle (4 in ChatDev_v1; the test cycle holds a nested one, found again inside
  it). A cycle is entered at the node its incoming edges point to; the entry's incoming edges from inside are cleared
  when it starts.
- **Order:** the graph with each cycle collapsed to a super node, topologically layered (Kahn's layers). Inside a cycle
  the same again with the entry's in-cycle edges removed, iterated up to 100 times until no node inside is triggered
  or a node outside is.

## Running a layer

The items of a layer (nodes or cycles) start together in a thread pool. Their order is a race (Python's set order,
which depends on `PYTHONHASHSEED`, and the threads' timing), and so is the order of the messages they send to a
common successor. The copy runs a layer's items one after another in the order the world log's node starts give
(`graph.WorldOrder`); the static check confirms the copy then takes the same path (`checks/port_check.py`).

## A node's execution (`_execute_node`, `_process_result`)

1. With `context_window != 0`, an agent's last output's `context_trace` (its tool loop's assistant messages; tool
   messages dropped) is put back into its input first (`_restore_context_trace`).
2. The node runs on its input queue:
   - **agent:** one tool loop (`request-assembly.md`), its last reply the output;
   - **literal:** its text as a message (role `user` unless set; `preserve_role`);
   - **passthrough:** its last input (only_last_message);
   - **loop_counter:** counts its runs; under the limit it emits nothing (the cycle goes on), at the limit
     `Loop limit reached (N)` and resets.
3. The input is cleared after the run unless `context_window == -1` (all kept) or, with 0, the kept messages stay.
4. Each outgoing edge: the condition on the output text; if it holds, `clear_context`/`clear_kept_context` clear the
   target's queue; with `carry_data` a clone goes to the target (role `user`, or `assistant` on a self-edge, unless
   `preserve_role`; `keep` from `keep_message`; metadata `source`); `trigger` marks the edge triggered.
5. With `context_window != 0` and no context trace restored, a pseudo self-edge keeps the node's own output in its
   queue as an `assistant` message.

Agents with `context_window: -1` (Programmer Code Review, Programmer Test Modification, Chief Product Officer,
Programmer Test Error Summary, Code Reviewer, Software Test Engineer) keep their whole history across rounds; the
others (Programmer Coding, Programmer Code Complete, Chief Executive Officer) start fresh each time.
