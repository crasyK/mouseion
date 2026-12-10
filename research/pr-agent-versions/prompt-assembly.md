# PR-Agent 0.51.0: prompt assembly

Every command sends **one** chat request: `messages = [system, user]`, both rendered from the command's Jinja2
templates (`jinja2.sandbox.SandboxedEnvironment(undefined=StrictUndefined)`) over one dict of variables, then fitted
to the token budget (`pr_agent/algo/token_budget.py`, `AttemptTokenBudget.fit_prompt_variable`: shrinks one optional
variable when the prompt is over budget; never needed here).

| Command | Templates | Tool class |
|---|---|---|
| `review`, `improve` (alias since 0.51) | `pr_reviewer_prompts.toml` (`pr_review_prompt.system`, `.user`) | `PRReviewer` |
| `describe` | `pr_description_prompts.toml` (the "only description" form: semantic file walkthrough and diagram are off for the local provider, which has no `gfm_markdown`) | `PRDescription`, model type WEAK (`model_weak` unset → `model`) |
| `ask` | `pr_questions_prompts.toml` | `PRQuestions` |

The templates and the settings' constant variables (`extra_instructions`, `require_*` switches, `num_max_findings`,
`is_ai_metadata`, the four prompt-boundary markers, …) are `harnesses/pr-agent/0.51.0/prompts.yaml`, written by
`checks/build_yaml.py` from a dump of PR-Agent's own render calls; byte-for-byte reproducible (the static check).

**Per-PR variables** (the host computes them; `prdiff.py`, `run.py command_values`):

- `title` and `branch`: the head branch name (the local provider has no PR title);
- `description`: `" ".join(commit messages main..HEAD)`; review: stripped then `process_description` (drops a
  PR-Agent-generated block); describe: `get_user_description` (stripped); ask: the full text. Each clipped to
  `max_description_tokens` 500 with o200k_base;
- `language`: the main language (`_language_percentages` over the HEAD tree's blob names, PR-Agent's extension table);
- `diff`: `diff-assembly.md`;
- review: `num_pr_files`, `date` (`datetime.now().strftime("%Y-%m-%d")`, logged by the launcher);
- describe: `include_file_summary_changes`;
- ask: `questions` = the command's arguments joined by spaces.

`commit_messages_str` is empty for the local provider, so the review's random prompt-boundary markers
(`artifacts.prompt_boundary_markers`, a fresh nonce per run) are rendered but never reach a request (the template
shows them only around commit messages); the host checks they don't.

`repo context`: the review looks up `AGENTS.md` (on the target branch); absent in every task → `""`. A task with it
would be NotCovered in the copy (not ported).
