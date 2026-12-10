# fx 0.0.16: memory

**None between runs in a Harbor trial.** fx has no memory tool and no memory block in its prompt (0.0.16 binary,
first request). What persists under `~/.fx` (Harbor copies this run's `~/.fx/sessions/v2/<id>/` to
`/logs/agent/sessions/v2/`):

- `sessions/v2/index.jsonl` (one line per session update, with a CRC) and `sessions/v2/<id>/log.jsonl`: an
  append-only event log with a CRC per line (`session_created`, `set prefs|permissions|language|usage|title`,
  `turn_started`, items `user`, `runtime_context`, `assistant_running`, `tool_running`, `assistant` with
  `provider_replay`, `tool_call` with `arguments_json` and `argument_integrity`, `tool_result` with `artifact_ref`,
  `file_review`, `turn_end`, `turn_committed`, `closed`), plus `blobs/<sha256>` for large items and a `lock` file;
- `settings.json` (rewritten on start: `yolo_acknowledged: true` added, a backup in `backups/`), `settings.lock`;
- `history.jsonl` (prompt history), compactor records when compaction ran.

The session log is the best per-run record of what the model saw: every reply's raw provider reasoning
(`provider_replay.parts_json`), every argument text, every result. A new trial is a new container, so nothing carries
over; `fx ask --resume-id` (not used by Harbor) would continue a session.
