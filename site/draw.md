# Drawing a harness as a Mouseion map

This file is for agents. It tells you how to describe any LLM harness (a coding agent, a workflow, a multi-agent
system) as a small JSON **map**, and how to turn the map into a drawing. You need neither Fausth nor Mouseion's
files: the map is the whole input.

- Draw page: https://crasyk.github.io/mouseion/#/draw (paste a map; it draws, copies a link, downloads an SVG)
- How-to page for people: https://crasyk.github.io/mouseion/#/howto
- 43 drawn examples: https://crasyk.github.io/mouseion/ (each opens in Draw as a starting map)

## What to deliver

1. The map as JSON (format below).
2. A Draw link: `https://crasyk.github.io/mouseion/#/draw/` + the map's JSON in base64url (no padding):

   ```python
   import base64, json
   link = "https://crasyk.github.io/mouseion/#/draw/" + base64.urlsafe_b64encode(
       json.dumps(m, separators=(",", ":")).encode()).decode().rstrip("=")
   ```
   A map in a public JSON file also opens with `#/draw?src=<url of the file>`.
3. For every amber chip, where it comes from (a file and line, a hook, a config key). Give it as the entry's
   `proof` (see `J`); it is shown when the chip is clicked. A chip you couldn't prove gets `"status": "unproven"`.

## How to study a harness

1. Find the **loop**: where the request is built, the model called, the tool calls run and the result appended.
   One loop with tools = an `agent`. A model call whose reply isn't followed by tools = a `call`.
2. Find the **program around it**: is the loop started by code that picks steps (a workflow: `seq`, `fork`,
   `membrane`), or by a model that starts other models with a tool (an agentic system: `caller`/`sub`)?
3. For each model: its **tools** (count, and what they can do: `caps`), the system prompt size (`prompt`) and the
   tool-schema size (`schema`) if you can measure them, a step limit (`cap`).
4. Everything the harness does **besides** forwarding messages is an intervention. Place each at its junction and
   name its family (tables below). Leave out what the model does by itself.
5. Draw only what you found. Grey (empty) junctions are a finding too.
6. Keep **structure** and **catalogue** apart. Draw only what changes the path a run takes (units, loops, gates,
   waits, hand-offs, shared state). Inventories (all state files, all modules, all lessons, all checks) go into
   `list` blocks or the atlas's `catalogue` tables, never into rows of code cards. A membrane means "hosts another
   lineage"; a frame that only groups is a `section`. Mark people, waits and outward writes with a `gate`, not with
   emoji in titles. A big system is several maps in an atlas (below), linked with `ref`.

## The map

```
{
  "name": "…",                  // the harness
  "lineage": "Agent",           // optional label: Workflow, Agent, AgenticSystem, Workflow(Agent), …
  "cycle": false,               // optional: the whole top-level seq repeats forever (an event loop)
  "tree": <unit or node>
}
```

or, for a system too big for one drawing, an **atlas**: several maps shown as tabs, plus catalogue tables under them:

```
{
  "name": "…",
  "maps": [{"id": "intake", "name": "1 · intake", "lineage": "Workflow(Agent)", "tree": …}, …],
  "catalogue": [{"title": "State files", "columns": ["file", "writers", "status", "proof"],
                 "rows": [["ledger.jsonl", "intake", "live", "ledger.ts:148"], …], "maps": ["intake"]}]
}
```

A `ref` with `"to": "<map id>"` opens that map when clicked. A catalogue table shows under the maps it lists in
`maps` (under all if it has none); clicking a part of the drawing highlights the rows that mention its title. Columns
named `status` and `proof` are drawn as tags and code.

### Units (things that run)

| field | meaning |
|---|---|
| `kind` | `agent` (a model with tools), `call` (a model call without tools), `code` (a program step: `title`, optional `note`, `proof`), `gate` (below) |
| `title` | its name; needed inside systems, and loops refer to it |
| `caps` | what its tools can do, from the list below; one icon each |
| `tools` | how many tools (defaults to the number of caps) |
| `prompt`, `schema` | short size labels, e.g. `"6.2k"` (system prompt in chars, tool schemas in bytes) |
| `cap` | a step limit, if one is set (a number) |
| `J` | interventions by junction: `{"in": {"squeeze": "note"}, "reply": …, "call": …, "result": …, "end": …}`. A family's value is a note, a count, an entry `{"note": "…", "proof": ["file:line"], "status": "live"}`, or a list of entries (one per hook; the chip is drawn stacked). The junction may also be just a list of families: `{"in": ["squeeze", "inject"]}` |
| `stop` | the end junction's kind: `block` (it can keep the model going, e.g. "todos not done, continue"), `non` (acts at the end without blocking, e.g. saves memory), `none` |
| `curators` | tool-less model calls the host makes at this agent's junctions: `{"in": [units], "call": [units], "end": [units], "result": [units]}` |

A `call` has no tools, so only its `in`, `reply` and `end` junctions are drawn.

A **gate** sits on the flow line: `{"kind": "gate", "gate": "person" | "wait" | "write", "title": "…", "note": "…"}`.
`person`: a person must act (approve, answer, merge), drawn as a diamond. `wait`: the program waits for a timer, a queue
or an outside event (circle). `write`: something leaves the system (a post, a push, a message), drawn as a dark box.

**Status** (on a `J` entry or a list item): `live` (default, proven), `unproven` (claimed, no proof yet: dashed chip,
hollow dot), `stale` (the proof no longer holds: faded), `off` (present but not running: grey, struck through). A
junction whose entries are all `off` draws grey.

### Junctions

| junction | when | drawn as |
|---|---|---|
| `in` | before each request (session start, user prompt, request building) | the ring around the model |
| `reply` | after the model answers, before tools run | the triangle on the call arrow |
| `call` | before a tool runs (argument checks, approval, repair) | the ring around the tool box |
| `result` | after a tool ran (output trimming, annotations) | the triangle on the return arrow |
| `end` | when the model stops | the bar before the end disc |

### Hook families (amber chips)

| key | name | what it does |
|---|---|---|
| `squeeze` | Squeeze context | keeps the conversation inside the window (compaction, pruning, summaries) |
| `inject` | Inject context | adds standing facts: environment, date, instructions, skills, permissions |
| `remind` | Remind / nudge | adds a reminder when something is off: stale todo, budget, no tool used |
| `rerender` | Re-render the task | rebuilds the prompt each step from a template (program-driven harnesses) |
| `repair` | Repair the call | fixes a malformed tool call: JSON, types, names, aliases |
| `guard` | Guard the call | drops or blocks a call: malformed, policy, write guard, call budget |
| `reask` | Re-ask the model | sends the model back after an empty, cut-off or badly formatted reply |
| `loop` | Catch loops | notices repeats, streaks of failures, no progress; nudges or ends |
| `limit` | Enforce limits | ends on step, time, cost, recursion or context limits |
| `fallback` | Fall back | switches model, API or tool mode when one fails |
| `trim` | Trim results | shortens tool output: truncate, head/tail, save to file |
| `annotate` | Annotate results | adds meta to results: exit codes, placeholders, edit feedback |
| `finish` | Check the finish | decides about the end: completion checks, keep going, submitted markers |
| `spawn` | Spawn a helper | starts another model run: titles, briefs, memory extraction, sub-agents |

### Capabilities (tool icons)

- `read`
- `edit`
- `write / create`
- `shell / code exec`
- `search files`
- `web`
- `skills`
- `subagents`
- `ask the user`
- `plans / todos / goals`
- `scheduling / background`
- `tool search / MCP`
- `memory`
- `finish`
- `other`

Anything else is `other`.

### Nodes (the program around the units)

| node | meaning |
|---|---|
| `{"seq": [a, b, c], "loops": [{"from": "c", "to": "a"}]}` | in order; a loop runs back by title, optionally through a unit: `"via": unit` (not in a wrapped seq) |
| `"wrap": 4` on a seq | breaks it into rows of 4, joined by a return line; loops across rows run in the left margin |
| `"stores": [{"title": "ledger.jsonl", "writes": ["a"], "reads": ["c"], "note": "…", "proof": […]}]` on a seq | state the steps share, drawn in a lane above them; dashed blue lines into the store are writes, out of it reads (by step title) |
| `{"fork": [a, b]}` | the program picks one branch |
| `{"exchange": [a, b]}` | two units hand work back and forth |
| `{"column": [a, b]}` | stacked alternatives: one way in, one hand-off out (rails on both sides) |
| `{"grid": [a, b, c], "cols": 2}` | blocks side by side with no flow between them (catalogue pages: sections, lists) |
| `{"section": "name", "body": node, "note": "…"}` | a dashed frame around part of the program; hosts nothing (unlike a membrane) |
| `{"list": "name", "items": ["…", {"title": "…", "status": "unproven", "note": "…", "proof": […]}], "show": 6, "icon": "database", "width": 320}` | many like things in one card: the first `show` items with status dots, a count, the rest on click |
| `{"ref": "label", "to": "map id"}` | a pointer to another map (dashed blue pill); in an atlas it opens that map |
| `{"membrane": "name", "body": node, "loop": true}` | a program step that hosts another lineage (drawn green); `loop` if it repeats |
| `{"group": node, "n": "5"}` | runs in parallel ×n (stacked cards) |
| `{"caller": agent, "sub": node}` | an agent that starts the sub-units with a tool: brief goes down, result comes back |

Models never talk to each other directly; a link between models is always through code (a node) or a tool
(`caller`).

## Examples

A single agent:

```json
{
  "name": "A coding agent",
  "lineage": "Agent",
  "tree": {
    "kind": "agent",
    "tools": 9,
    "prompt": "6.2k",
    "schema": "9.1k",
    "cap": 50,
    "caps": [
      "read",
      "edit",
      "write / create",
      "shell / code exec",
      "search files",
      "web",
      "plans / todos / goals"
    ],
    "J": {
      "in": {
        "squeeze": "compaction at 80 % of the window",
        "inject": "AGENTS.md, date and OS"
      },
      "reply": {
        "reask": "an empty reply is asked again"
      },
      "call": {
        "guard": "shell commands need approval"
      },
      "result": {
        "trim": "tool output cut at 30k chars"
      },
      "end": {
        "finish": "the todo list must be done"
      }
    },
    "stop": "block"
  }
}
```

A workflow hosting an agentic system:

```json
{
  "name": "A research team",
  "lineage": "Workflow(AgenticSystem)",
  "tree": {
    "seq": [
      {
        "kind": "call",
        "title": "brief"
      },
      {
        "membrane": "research",
        "body": {
          "caller": {
            "kind": "agent",
            "title": "lead",
            "tools": 2,
            "caps": [
              "subagents",
              "finish"
            ],
            "J": {
              "call": {
                "spawn": "research(topic) starts a researcher"
              }
            }
          },
          "sub": {
            "n": "4",
            "group": {
              "kind": "agent",
              "title": "researcher",
              "tools": 2,
              "caps": [
                "web",
                "read"
              ]
            }
          }
        }
      },
      {
        "kind": "call",
        "title": "report"
      }
    ]
  }
}
```

Every addition at once (gates, a store, a wrapped seq, statuses, a ref, a list, an atlas with a catalogue): pick
"example: A ticket fixer (every addition)" under *Start from…* on the Draw page.

Draw reports errors (unknown families, junctions, kinds, gates) and warnings (unknown capabilities or statuses,
`call`/`result` on a tool-less call, loops or stores naming a step that isn't in the seq, refs to a missing map)
under the editor. Fix them before you hand the link over. Add `?view` to a link (`#/draw/<map>?view`) to open it
without the editor.
