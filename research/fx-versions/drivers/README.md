# Drivers (offline captures of fx 0.0.16)

The same `netjail.c`, `stub.py`, `capture.py`, `harbor_cmd.py` as for Grok Build (see
`../../grok-build-versions/drivers/README.md`); paths point at the 2026-11-26 session scratchpad.

Typical capture (Harbor's `~/.fx/settings.json` with `base_url` `http://127.0.0.1:<port>/r/TRIAL/v1`; `~/.fx` must
not be group-writable):

```bash
python3 -I capture.py --label ours --workdir RUNS --port 47870 --after 5 --cwd RUNS/ours/app \
  --env HOME=RUNS/ours/home --env PATH=/usr/bin:/bin --env AI_GATEWAY_API_KEY=sk-DUMMY-KEY \
  --env FX_AUTO_UPGRADE=0 --env FX_MODEL=kit.glm-5.3-flash --env FX_PROVIDER=runtime --env FX_SOUND=0 -- \
  fx ask --yolo --json -- "$TASK"
```

Pass the task from Python (`subprocess` argv) when it ends with a newline: `"$(cat file)"` drops it.

Later requests: copy a session into `HOME/.fx/sessions/v2/<id>/` (keep its `lock` file and `index.jsonl`/`index.lock`;
folders not group-writable), define a provider whose binding hash equals the one stored in the session's `set prefs`
(`sha256("fx-configured-provider-v1" ‖ for each of id, protocol, base_url, auth type, auth env: 8-byte big-endian
length ‖ bytes)`), run `fx ask --yolo --json --resume-id <id> -- "Continue."`, and cut the request's `messages` after
the step you want (the new turn adds a user message with an `<fx-context-update>` and, for an earlier finished turn,
a "Session file evidence" user message before its final reply).
