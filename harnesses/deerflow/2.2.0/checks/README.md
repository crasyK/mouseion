# DeerFlow 2.2.0 checks

| File | What |
|---|---|
| `build_yaml.py` | writes `harness.yaml` and `summary.yaml` from `research/deerflow-versions/`; `--check` compares |
| `first_check.py` | the static check (its docstring): DeerFlow's own code offline on recorded answers and searches, its requests against the recorded ones, the copy's replay of each offline run, and one-byte changes the replay must catch |
| `deerflow_side.py` | runs `runs/2026-12-10-deerflow-rec1/deerflow_run.py` (the launcher the recordings used) with sockets blocked and the model answered in process (`scenarios.py`) |
| `scenarios.py` | `replay:<recording>`: the recording's answers by `seq` |
| `replay_search.py` | a SearXNG stand-in answering from a world log's search lines |

## DeerFlow's environment (once)

```
git clone --branch v2.2.0 --depth 1 https://github.com/bytedance/deer-flow <dir>
git -C <dir> rev-parse HEAD      # 58fc5bd5b8e6ea46538e9481ba06ca2a46e14e2a
cd <dir>/backend && uv sync --frozen --no-dev
```

## Run

```
.venv/bin/python -I harnesses/deerflow/2.2.0/checks/first_check.py <dir> <scratch dir>
```

It reads the first recording job's recordings and world logs in `recordings/openrouter/` (local, not committed: they
hold the decrypted questions), takes about 5 minutes and ends with `ALL OK`. Its offline runs were the run
manifest's entries until the direct re-recording (rec1c) replaced them; they stay in `recordings/openrouter/deerflow-offline/` (copy
`<scratch dir>/<id>/{recording,world}.jsonl` to `recordings/openrouter/deerflow-offline/<id>{,.world}.jsonl`).
