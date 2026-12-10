# mini-swe-agent 2.4.6: memory

**None.** Nothing carries over between turns except the message list, and nothing between runs: no memory files, no
skills, no session store the agent reads. What it writes:

- the trajectory (`--output`, under Harbor `/logs/agent/mini-swe-agent.trajectory.json`), rewritten after every step:
  every message with its `extra` (the raw response, cost, timestamps, raw command outputs), the config, the exit
  status and the submission. It is never read back by the agent.
- the global config dir `~/.config/mini-swe-agent/` (`MSWEA_GLOBAL_CONFIG_DIR`): a `.env` that `mini-extra config`
  writes and every start loads into the environment (`dotenv.load_dotenv`). Under Harbor it is empty or absent
  (`MSWEA_CONFIGURED=true` skips the setup). A `.env` there could set `MSWEA_MODEL_NAME`, keys, or any environment
  variable, which would reach the commands' environment and the template variables; nothing in a Harbor run writes
  one.
- `last_mini_run.traj.json` there when no `--output` is given (Harbor gives one).

The only state inside a run besides messages: the format-error count (resets after a clean step) and cost/call
counters (`model_stats`, no limit under Harbor).

To give mini-swe-agent memory between trials one would have to change its config (e.g. a task prefix in
`instance_template`) or the environment; nothing in 2.4.6 supports it. Mouseion's wrapper saves the config dir
(`home.tgz`) only for completeness.
