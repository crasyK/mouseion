# Vanna 2.0.2: memory, compaction, side calls

## Memory (DemoAgentMemory, the quickstart's)

An in-process list, nothing on disk; it lives as long as the agent, so across every question one server (here: one
launcher process) answers. Two kinds:
- **tool memories**, written only by the model through `save_question_tool_args` (question, tool name, args) and read
  only through `search_saved_correct_tool_uses`: every saved memory (filtered by tool name) is scored against the
  normalised query (lower case, whitespace collapsed) as `max(Jaccard over whitespace tokens, difflib.SequenceMatcher
  ratio)`, kept at ≥ the threshold, sorted by score (stable), cut to `limit`. Deterministic: the copy ports it
  (`tools.Memory`, checked against DemoAgentMemory on 300 random cases);
- **text memories**: no tool writes them in the quickstart, so `DefaultLlmContextEnhancer` (which would append matches
  to the system prompt before the first request) never adds anything.

The system prompt orders the model to search before any tool and to save after a success. Within one question the
search can only find what earlier questions saved; the recording run's `memory` task asks two toxicology questions
(BIRD 241 and 331, whose texts DemoAgentMemory scores 0.956) in one process for that reason. The copy keeps the memory
(and the CSV files) in the host across the two Fausth runs of such a task.

Conversations (`MemoryConversationStore`) are kept per id; each question starts a new one, so no history crosses
questions.

## Compaction

None. No conversation filter is configured; the loop ends after 10 tool rounds anyway.

## Side calls

None. The agent sends only the chat completions of its loop: no title, no summary, no model listing, no telemetry
(the quickstart registers no observability provider or audit logger). The FastAPI server the notebook starts is not
used (`world.md`).
