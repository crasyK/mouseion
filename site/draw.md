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
3. For every amber chip, where it comes from (a file and line, a hook, a config key). A note in the map (see `J`)
   is shown when the chip is clicked, so put the evidence there.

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

## The map

```
{
  "name": "…",                  // the harness
  "lineage": "Agent",           // optional label: Workflow, Agent, AgenticSystem, Workflow(Agent), …
  "cycle": false,               // optional: the whole top-level seq repeats forever (an event loop)
  "tree": <unit or node>
}
```

### Units (things that run)

| field | meaning |
|---|---|
| `kind` | `agent` (a model with tools), `call` (a model call without tools), `code` (a program step, only `title`) |
| `title` | its name; needed inside systems, and loops refer to it |
| `caps` | what its tools can do, from the list below; one icon each |
| `tools` | how many tools (defaults to the number of caps) |
| `prompt`, `schema` | short size labels, e.g. `"6.2k"` (system prompt in chars, tool schemas in bytes) |
| `cap` | a step limit, if one is set (a number) |
| `J` | interventions by junction: `{"in": {"squeeze": "note"}, "reply": …, "call": …, "result": …, "end": …}`. A family's value is a note (shown on click; put the evidence here), a count, or the junction is just a list: `{"in": ["squeeze", "inject"]}` |
| `stop` | the end junction's kind: `block` (it can keep the model going, e.g. "todos not done, continue"), `non` (acts at the end without blocking, e.g. saves memory), `none` |
| `curators` | tool-less model calls the host makes at this agent's junctions: `{"in": [units], "call": [units], "end": [units], "result": [units]}` |

A `call` has no tools, so only its `in`, `reply` and `end` junctions are drawn.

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
| `{"seq": [a, b, c], "loops": [{"from": "c", "to": "a"}]}` | in order; a loop runs back by title, optionally through a unit: `"via": unit` |
| `{"fork": [a, b]}` | the program picks one branch |
| `{"exchange": [a, b]}` | two units hand work back and forth |
| `{"column": [a, b]}` | stacked alternatives, no arrows |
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

Draw reports errors (unknown families, junctions, kinds) and warnings (unknown capabilities, `call`/`result` on a
tool-less call) under the editor. Fix them before you hand the link over.
