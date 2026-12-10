# PR-Agent 0.51.0: diff assembly (`pr_agent/algo/pr_processing.py`, `git_patch_processing.py`)

`get_pr_diff`, full-diff path (every task here is far below the 256,000-token budget, so the compressed and
multi-call paths are never taken; the copy refuses them: `prdiff.check_fits`, a byte bound of 250,000, since tokens
≤ bytes):

1. the provider's diff files (`LocalGitProvider.get_diff_files`: `Diffable.diff(head, create_patch=True, R=True)`
   against the merge base with the target branch; both blob texts, the patch, new/deleted/renamed flags);
2. `filter_ignored`: `ignore.toml` globs and regexes (default `vendor/**`);
3. the language filter: files with a bad extension (`language_extensions.toml`, `bad_extensions.default`) drop out
   and are listed later;
4. `sort_files_by_main_languages`: files grouped by language, the main languages first;
5. `extend_patch` per file: 5 lines before, 1 after, with dynamic context (up to 10 lines back to the enclosing
   `def`/`class`-like line); skipped for `.md` and `.txt`;
6. the format: review → `decouple_and_convert_to_hunks_with_lines_numbers` (`## File: '…'`, then `__new hunk__` with
   line numbers and `__old hunk__`); deleted files leave the patch list and get a notice; describe and ask → the
   plain `## File: '…'` patch form;
7. the metadata sections after the patches: filtered files, deleted files.

Ported line for line in `harnesses/pr-agent/0.51.0/prdiff.py`; its inputs are the world log's raw GitPython answers.
