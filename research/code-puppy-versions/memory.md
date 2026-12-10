# Code Puppy 0.0.971: memory

- **Within a run:** the message history (pydantic-ai `ModelMessage`s) of the main agent, and one per sub-agent
  session (`invoke_agent` with a `session_id` continues a sub-agent's memory within the process).
- **Rules files:** `~/.code_puppy/AGENTS.md` and the project's `.code_puppy/AGENTS.md` / `./AGENTS.md`, read into
  the system prompt at agent build (`prompt-assembly.md` §1).
- **Sessions on disk:** a headless run always saves its history to
  `~/.code_puppy/autosaves/auto_session_<date>_<time>_<µs>_<pid>.json` plus a `_meta.json` (even with Harbor's
  `auto_save_session = false`), and records it for `-r`/quick-resume. Nothing reads it back unless a later run is
  started with `-r NAME`; Harbor never does.
- **Kennel** (`puppy_kennel` plugin): a memory store under `~/.code_puppy/kennel` with its own tools and a
  `load_prompt` fragment; empty in a fresh home, so nothing reaches the prompt (no kennel tools appeared in the tool
  list either).
- **Skills:** `~/.code_puppy/skills` and plugin skills; loaded on `activate_skill`.
- **Across Harbor trials:** none. Each trial starts with a fresh `$HOME/.code_puppy` holding only Harbor's two
  files.

Worth keeping from a trial (the wrapper's `HOME_DIRS`): `$HOME/.code_puppy` (autosaved session = the full
pydantic-ai history, `tool_output_spill/` = the spilled results the replay needs, `logs/`).
