# R&D-Agent 1.0.0: the data-science loop and its model calls

`rdagent data_science --competition <task> --loop-n <n>` → `DataScienceRDLoop` (a `LoopBase` with steps
`direct_exp_gen → coding → running → feedback → record`, one loop at a time with the settings used). Templates are
Jinja (`T("<module>:<key>").r(**ctx)`: StrictUndefined, includes by URI, the result `.strip("\n")` and runs of three
newlines collapsed to two) over R&D-Agent's YAML prompt files; the entry's `prompts.yaml` is those files, made by
`checks/build_yaml.py`.

## Start: the scenario (`DataScienceScen`)

1. Two environment checks (`which strace || echo MISSING`, `python -m coverage --version || echo MISSING`).
2. `description.md` and a description of the data folder (file tree, CSV heads: R&D-Agent's own code; logged).
3. **Call: competition analysis** (`scen.prompts:competition_description_template`, json_mode, target
   `Dict[str, str | int | bool]`): task type, data type, descriptions, submission spec, metric name and direction.
   The scenario description every later prompt carries (`scenario_description`) is made from it plus the time limits
   and `python runtime_info.py`'s output in the code environment.

## direct_exp_gen (`ParallelMultiTraceExpGen` → `DSProposalV2ExpGen.gen`)

The scheduler picks a new root (loop 1) or the last leaf (loop 2). The default plan is
`{"draft": false, "suggest_model_architecture": false, "suggest_model_ensemble": false}` (no planner: templates
read it as `plan`).

4. **Call(s): problems.** With `m = max(0, 3 - ((3·SOTA + 2·failed) // 2) // 4)` over the selected branch: scenario
   problems (`prompts_v2:scenario_problem`) when m > 0, feedback problems (`prompts_v2:feedback_problem`) when m < 3.
   json_mode, target `Dict[str, Dict[str, str]]`.
5. **Call: hypotheses** (`prompts_v2:hypothesis_gen`; one hypothesis per problem with five scores), target
   `Dict[str, Dict[str, str | Dict[str, str | int]]]`, under `wait_retry` (11 tries; also when the reply's problem
   names aren't the asked ones). Ranking: weighted sums (0.2, 0.4, 0.2, 0.1, 0.1) summed by pandas, sorted, top 5;
   the pick is `md5(Series.to_string())` modulo a weighted index pool (inspired ×2, scenario problems ×m, feedback
   problems ×(3−m)).
6. **Call: task design** (`prompts_v2:task_gen` with the pipeline output format), target
   `Dict[str, str | List[str] | Dict[str, str]]`: the sketch for `main.py`. A `packages` list runs
   `python package_info.py <packages>` in the code environment (its output goes to the coder).

## coding (`PipelineCoSTEER`: CoSTEER over one task, up to `DS_CODER_MAX_LOOP` steps)

Each step: query the knowledge base (former tries of this task, the most similar solved task by embedding), then:

7. **Call: pipeline coder** (`pipeline.prompts:pipeline_coder`; the reply's ```python block is `main.py`).
8. The evaluator runs `strace … python -m coverage run main.py --debug` on the sampled data (600 s), checks the
   sample-submission file wasn't opened, reads `scores.csv` (pandas), runs `test/submission_format_test.py`, and
   **calls the evaluator** (`pipeline.prompts:pipeline_eval`, `build_cls_from_json_with_retry` →
   `DSCoderFeedback`); failed checks override its decision.
9. The knowledge base learns the step (embedding new nodes when a task succeeds).

It stops when the evaluator accepts or after the steps; all failed → `CoderError` (the loop skips to `record`).

## running (`DSCoSTEERRunner`, one step at `DS_RUNNER_MAX_LOOP=1`)

10. The full run `python -m coverage run main.py` (3600 s); the EDA part of stdout is kept as `EDA.md`;
    **Call: runner evaluator** (`dev.runner.prompts:DSCoSTEER_eval` → `DSRunnerFeedback`, with the hyperparameter
    check when the first loop's run used less than the whole time). No `scores.csv` → `RunnerError`.

## feedback (`DSExperiment2Feedback`)

11. **Call: experiment feedback** (`dev.prompts:exp_feedback`, target `Dict[str, str | bool | int]`): the SOTA, the
    diff against it, the scores; "Replace Best Result" decides whether this becomes the SOTA; an evaluation "not
    aligned with the task" rejects it.

## record

The experiment and its feedback join the trace (an exception's feedback for a skipped loop). Three failed loops in
a row with no SOTA → the competition is analysed again (call 3 once more).

## Text R&D-Agent's code makes from run outputs

Each run's stdout passes `filter_redundant_text` (escape codes and progress bars removed, lines repeated more than a
tenth of the time dropped; past 10% of `chat_token_limit` tokens a model call trims it: never reached in the
recordings) and `shrink_text` (400 lines of context, lines of 10,000 characters), cached by the stdout's md5.
