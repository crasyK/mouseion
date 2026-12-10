# Mouseion: design

## Aim

Mouseion rebuilds widely used agent harnesses as Fausth harness files, so that how they differ is visible in
black and white: compare two entries file by file. The target is the layer that connects a model to its
environment (prompts, tools, request assembly, compaction, side calls, retries), not the integrations that make each
harness popular. A rebuild is good when a real model, run after run, could not tell it is not inside the original.

Fausth stays spartan: rebuilding drives small, focused spec changes that make a solution possible, not features.
The rebuilds are templates people can copy; they never enter the spec.

## What counts as a token-identical rebuild

1. **Record.** Run the original harness on a task with the recording proxy between it and the model. The proxy keeps
   every request body and every reply; the run keeps what the harness's tools returned.
2. **Replay.** Run the rebuild on the same recording: feed it the recorded replies in order, and give its tools the
   recorded results.
3. **Compare.** Diff each request the rebuild sends against the original's, as JSON (member by member) and as bytes;
   where checked, also the sequence of requests on the wire (side calls, probes, retries).

No difference on every recorded run means the rebuild is token-identical. A difference is one of three kinds, and
only the third changes Fausth:

| Kind | Example | Fix |
|---|---|---|
| A value the host supplies | the date, the working folder, the OS name in the system prompt | the runner passes it in |
| A tool mistake | the rebuild cuts a command's output at a different byte than the original | fix the runner's tool |
| Something Fausth can't express | actions parsed out of plain text instead of tool calls | a proposal in the entry's `SPEC-DIFF.md`; the smallest spec change that closes it, with tests in every engine and a conformance fixture |

The recordings are the entry's fixtures: an entry stays in the library only while it replays as expected
(`tools/verify.py`). Each entry pins the exact version of the original it rebuilds.

## An entry

| Part | What |
|---|---|
| Harness file | the Fausth file, with comments on the reference tools at their declarations (comments vanish from the resolved harness, so they change neither its hash nor the tokens) |
| Bare runner | the harness in its most bare form: a Fausth engine, the minimal tools it expects, a model connection; it also replays recordings |
| Recordings | local fixtures the entry replays against (not in git) |
| Notes | source version and commit, licence and attribution, how the original maps to Fausth, the gaps |

Each runner is written in the original's language (TypeScript, Python or Rust) on Fausth's matching engine. What
every runner needs and isn't the harness's own lives in the shared runner library `lib/`, once per language, with
the three libraries mirroring each other as Fausth's engines do.

Families show up as what a harness file contains (memory tools, sub-agents, schedules, compaction rules), not as a
separate taxonomy; descendants (harnesses built on another's code) are diffed against their parent's entry.

## How the library grew

Harnesses were taken in rounds of about four, each round ending with a review of the entries' `SPEC-DIFF.md`
proposals and, where the review decided so, a Fausth release (0.7.0 to 0.7.7). Coding agents came first, recorded on
Terminal-Bench 2.1 through Harbor at pinned versions; specialized harnesses (browser agents, deep research, ML
engineering, data and SQL, code review, assistants, multi-agent systems) followed, on task sets of their own kind.
Before a round, each candidate is checked for its licence, its language and above all whether it can be pointed at
another endpoint; a harness that only talks to its vendor's service is noted as out of reach rather than forced, and
no vendor traffic is intercepted.

The Harness Leaderboard (Joel Niklaus, Apache-2.0) was an inspiration: real benchmarks through Harbor, harnesses as
shipped at pinned versions, and a proxy that sees every model call.

## Recordings and data

Recordings hold the originals' complete traffic, so they stay local and are never published. The same goes for
`data/` (trial outputs with task data, including benchmark questions that must not be republished). Run folders keep
what is needed to record again: wrappers, driver scripts, task lists by name or hash.
