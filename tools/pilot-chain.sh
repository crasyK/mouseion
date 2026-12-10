#!/usr/bin/env bash
# pilot-chain.sh: record the specialized pilot (decisions 33-34; docs/specialized-pilot.md) on the gaming PC, one
# job at a time, from the homeserver (where the recording proxy writes recordings/). Modelled on compact-chain.sh
# (its fixed bugs kept fixed: the list is read on fd 3, loop variables are local): waits for SSH (Tailscale check mode
# may need the user's approval; one wake through pc-wake per wait, never more), copies the run folder, keeps Windows
# awake (pid file on the PC), pauses on KIT's daily quota error until 00:05 UTC and re-runs that job, keeps per-job
# done markers and a status file.
#
#   tools/pilot-chain.sh run smokes        # each entry's smoke job
#   tools/pilot-chain.sh run mains         # each entry's ~10 tasks (an entry whose smoke isn't done is skipped)
#   tools/pilot-chain.sh status
#
# Budget guard: a job is not started when today's KIT requests (counted from recordings/, UTC day) plus its estimate
# pass PILOT_BUDGET (1800); the chain then sleeps until 00:05 UTC and goes on (KIT: 2,000 a day per key). A run with
# a BLOCKED file is skipped. State in data/pilot-chain/ (gitignored): <job>.done, <job>.failed (remove to retry),
# status.txt, chain.log.
#
# Start it as a user unit so it survives the session (from mouseion/):
#   systemd-run --user --unit=pilot-chain --working-directory="$PWD" \
#     -p StandardOutput=append:$PWD/data/pilot-chain/chain.out -p StandardError=append:$PWD/data/pilot-chain/chain.out \
#     /bin/bash tools/pilot-chain.sh run smokes
set -uo pipefail

REPO="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
PC="${PILOT_PC:-${MOUSEION_PC:-user@192.0.2.3}}"
PC_RUNS="mouseion/runs"
STATE="${PILOT_STATE:-$REPO/data/pilot-chain}"
BUDGET="${PILOT_BUDGET:-1800}"
# PILOT_PROVIDER=openrouter (2026-12-09, the user: the mains run now on OpenRouter credits): recordings from the
# second proxy (port 8789, recordings/openrouter/), no daily budget, and the chain stops on a credits error.
PROVIDER="${PILOT_PROVIDER:-kit}"
REC="$REPO/recordings"
if [ "$PROVIDER" = openrouter ]; then REC="$REPO/recordings/openrouter"; BUDGET=1000000000; fi
POLL="${PILOT_POLL:-60}"
KEEPAWAKE_SRC="$REPO/runs/2026-11-25-pi-rec1/keepawake-for.ps1"
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
PIDFILE=".cache/mouseion-compact-keepawake.pid"
QUOTA_TEXT="Daily request quota exceeded"
[ "$PROVIDER" = openrouter ] && QUOTA_TEXT="Insufficient credits"
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30)

ENTRIES=(aide browser-use pine open-deep-research)
declare -A JOBS_DIR=([aide]=mouseion/aide/jobs [browser-use]=mouseion/browser-use/jobs [pine]=mouseion/pine/jobs
                     [open-deep-research]=mouseion/odr/jobs)
declare -A SMOKE_ENV=([aide]="ONLY=iris STEPS=2" [browser-use]="ONLY=smoke" [pine]="ONLY=00-smoke"
                      [open-deep-research]="ONLY=smoke")
declare -A EST_SMOKE=([aide]=8 [browser-use]=15 [pine]=10 [open-deep-research]=45)
declare -A EST_MAIN=([aide]=260 [browser-use]=220 [pine]=140 [open-deep-research]=520)

mkdir -p "$STATE"
NOW=""
log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$STATE/chain.log"; }
folder() { echo "2026-12-10-$1-rec1"; }
job_name() {
  # shellcheck disable=SC2016
  sed -n 's/^JOB=\${JOB:-\(.*\)}$/\1/p' "$REPO/runs/$(folder "$1")"/record-*.sh | head -1
}

requests_today() {  # KIT requests forwarded by the proxy since 00:00 UTC (proxy answers excluded)
  python3 -I - "$REC" <<'EOF'
import json, sys, time
from pathlib import Path
start = time.time() // 86400 * 86400
n = 0
for f in Path(sys.argv[1]).glob("*.jsonl"):
    if f.stat().st_mtime < start or f.name.startswith("_") or f.name.endswith(".world.jsonl"):
        continue
    with f.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if (e.get("ts") or 0) >= start and not e.get("answered_by"):
                n += 1
print(n)
EOF
}

state_of() {  # state_of <entry> <smoke|main>
  local j; j="$(job_name "$1")"; [ "$2" = smoke ] && j="$j-smoke"
  if [ -e "$REPO/runs/$(folder "$1")/BLOCKED" ]; then echo "blocked: $(head -1 "$REPO/runs/$(folder "$1")/BLOCKED")"
  elif [ -e "$STATE/$j.done" ]; then echo "done ($(cut -c1-20 "$STATE/$j.done"))"
  elif [ -e "$STATE/$j.failed" ]; then echo "FAILED: $(head -1 "$STATE/$j.failed")"
  else echo "to do"; fi
}

status() {
  {
    echo "pilot-chain status $(date -u +%FT%TZ); now: ${NOW:-idle}; note: ${1:-}"
    echo "KIT requests today (UTC, from recordings/): $(requests_today) of budget $BUDGET (quota 2000)"
    local k
    for k in "${ENTRIES[@]}"; do printf '  %-20s smoke: %-40s main: %s\n' "$k" "$(state_of "$k" smoke)" "$(state_of "$k" main)"; done
  } > "$STATE/status.txt.tmp" && mv "$STATE/status.txt.tmp" "$STATE/status.txt"
}

wait_ssh() {  # up to 8 h; Tailscale check mode prints a login link the user must approve
  local t0 woke=0; t0=$(date +%s)
  until "${SSH[@]}" "$PC" true 2>/dev/null; do
    if [ "$woke" = 0 ]; then  # one Wake-on-LAN through pc-wake on the Spark per wait, never more
      woke=1
      ( set -a; . "${GATEWAY_ENV_FILE:?set GATEWAY_ENV_FILE}" >/dev/null 2>&1; set +a
        curl -s -m 10 -o /dev/null -X POST -H "Authorization: Bearer $PC_WAKE_KEY" "${MOUSEION_GATEWAY_URL:-http://192.0.2.2:8790}/wake" ) \
        && log "PC unreachable: sent one wake" || true
    fi
    status "waiting for SSH to $PC (Tailscale approval?)"
    [ $(( $(date +%s) - t0 )) -gt 28800 ] && { log "no SSH for 8 h; stopping"; exit 4; }
    sleep 60
  done
}
pc() { wait_ssh; "${SSH[@]}" "$PC" "$@"; }

copy_run() {
  local f=$1 i
  for i in 1 2 3 4 5 6; do
    wait_ssh
    rsync -aL --exclude __pycache__ -e "${SSH[*]}" "$REPO/runs/$f/" "$PC:$PC_RUNS/$f/" && return 0
    log "rsync of $f failed (try $i)"; sleep 60
  done
  return 1
}

keepawake() {
  rsync -a -e "${SSH[*]}" "$KEEPAWAKE_SRC" "$PC:.cache/mouseion-keepawake-for.ps1" 2>/dev/null || true
  pc "p=\$(cat $PIDFILE 2>/dev/null); if [ -n \"\$p\" ] && kill -0 \"\$p\" 2>/dev/null; then exit 0; fi; \
      nohup $PS -NoProfile -ExecutionPolicy Bypass -File \"\$(wslpath -w \$HOME/.cache/mouseion-keepawake-for.ps1)\" \
      -Minutes 1440 </dev/null >/dev/null 2>&1 & echo \$! > $PIDFILE" || true
}

sleep_until_reset() {
  local now t; now=$(date -u +%s); t=$(date -u -d "$(date -u +%F) 00:05" +%s)
  [ "$t" -le "$now" ] && t=$((t + 86400))
  log "KIT budget/quota: sleeping until $(date -u -d "@$t" +%FT%TZ)"
  status "paused for KIT's daily quota until $(date -u -d "@$t" +%FT%TZ) (${1:-})"
  sleep $((t - now))
}

quota_hit() {
  find "$REC" -maxdepth 1 -name '*.jsonl' -newer "$1" -print0 2>/dev/null | xargs -0 -r grep -l "$QUOTA_TEXT" \
    2>/dev/null | head -1 | grep -q .
}

# run_job <entry> <smoke|main> -> 0 done, 1 failed (marked)
run_job() {
  local k=$1 phase=$2 f j job jobs unit marker est used env tasks rc
  f="$(folder "$k")"; j="$(job_name "$k")"; jobs="${JOBS_DIR[$k]}"
  if [ "$phase" = smoke ]; then job="$j-smoke"; env="${SMOKE_ENV[$k]}"; est=${EST_SMOKE[$k]}
  else job="$j"; env=""; est=${EST_MAIN[$k]}; fi
  unit="mouseion-pilot-$job"
  local -a envflags=(-E "JOB=$job"); local kv
  for kv in $env; do envflags+=(-E "$kv"); done
  while :; do
    used="$(requests_today)"
    if [ $((used + est)) -gt "$BUDGET" ]; then
      log "budget: $used requests today + ~$est for $job > $BUDGET"
      sleep_until_reset "before $job"; continue
    fi
    NOW="$job"
    keepawake
    pc "[ -e $jobs/$job ] && mv $jobs/$job $jobs/$job.aside-\$(date +%s) || true"
    marker="$STATE/$job.start"; touch "$marker"
    log "start $job ($f; ~$est requests; $used used today)"
    status "running $job"
    pc "rm -f \$HOME/$jobs/$job.exit; mkdir -p \$HOME/$jobs; systemd-run --user --collect --unit=$unit \
        -p ExecStopPost='/bin/rm -f /mnt/c/llm/control/pause.flag' \
        -p StandardOutput=append:\$HOME/$jobs/$job.console.log -p StandardError=append:\$HOME/$jobs/$job.console.log \
        ${envflags[*]} /bin/bash -c 'cd \$HOME/$PC_RUNS/$f && ./record-*.sh; echo \$? > \$HOME/$jobs/$job.exit'" \
      || { log "could not start $job"; echo "could not start the unit" > "$STATE/$job.failed"; return 1; }
    local quota=0 st
    while :; do
      sleep "$POLL"
      if quota_hit "$marker"; then quota=1; break; fi
      st="$("${SSH[@]}" "$PC" "systemctl --user is-active $unit" 2>/dev/null)" || true
      case "$st" in active|activating|deactivating|reloading) continue ;; esac
      "${SSH[@]}" "$PC" true 2>/dev/null || { wait_ssh; continue; }
      st="$("${SSH[@]}" "$PC" "systemctl --user is-active $unit" 2>/dev/null)" || true
      case "$st" in active|activating|deactivating|reloading) continue ;; esac
      break
    done
    if [ $quota = 1 ] || quota_hit "$marker"; then
      if [ "$PROVIDER" = openrouter ]; then
        log "OpenRouter credits error during $job: stopping it and the chain"
        pc "systemctl --user stop $unit 2>/dev/null; true"; echo "credits ran out" > "$STATE/$job.failed"; exit 3
      fi
      log "KIT quota error during $job: stopping it; it re-runs after the reset"
      pc "systemctl --user stop $unit 2>/dev/null; true"
      sleep_until_reset "$job re-runs"; continue
    fi
    rc="$(pc "cat \$HOME/$jobs/$job.exit 2>/dev/null")"
    tasks="$(pc "ls -d \$HOME/$jobs/$job/*__*/ 2>/dev/null | xargs -r -n1 basename")"
    local missing="" t n=0
    for t in $tasks; do
      n=$((n + 1)); [ -s "$REC/$t.jsonl" ] || missing="$missing $t"
    done
    if [ "$rc" != 0 ] || [ "$n" = 0 ]; then
      echo "exit ${rc:-none}; trials $n; without a recording:${missing:- none}" > "$STATE/$job.failed"
      log "FAILED $job: $(cat "$STATE/$job.failed")"; NOW=""; return 1
    fi
    echo "$(date -u +%FT%TZ) trials: ${tasks//$'\n'/ }; without a recording:${missing:- none}" > "$STATE/$job.done"
    log "done $job: $n trials, without a recording:${missing:- none} ($(requests_today) requests today)"
    NOW=""; return 0
  done
}

run_phase() {
  local phase=$1 k f j
  trap 'NOW=""; status "chain exited"' EXIT
  log "phase $phase starts (budget $BUDGET, $(requests_today) requests today)"
  while read -r k <&3; do
    f="$(folder "$k")"; j="$(job_name "$k")"
    [ -e "$REPO/runs/$f/BLOCKED" ] && { log "skip $k: blocked"; continue; }
    if [ "$phase" = smoke ]; then
      [ -e "$STATE/$j-smoke.done" ] || [ -e "$STATE/$j-smoke.failed" ] && continue
    else
      [ -e "$STATE/$j-smoke.done" ] || { log "skip $k: smoke not done"; continue; }
      [ -e "$STATE/$j.done" ] || [ -e "$STATE/$j.failed" ] && continue
    fi
    copy_run "$f" || { echo "rsync failed" > "$STATE/$j-$phase.failed"; continue; }
    run_job "$k" "$phase"
  done 3< <(printf '%s\n' "${LIST[@]}")
  log "phase $phase finished ($(requests_today) requests today)"
  status "phase $phase finished"
}

LIST=("${ENTRIES[@]}")
[ -n "${PILOT_ENTRIES:-}" ] && read -r -a LIST <<< "$PILOT_ENTRIES"   # e.g. PILOT_ENTRIES="aide pine"
case "${1:-}" in
  run) case "${2:-}" in smokes) run_phase smoke ;; mains) run_phase main ;; *) echo "run smokes|mains" >&2; exit 2 ;; esac ;;
  status) status "status asked"; cat "$STATE/status.txt" ;;
  *) sed -n '2,22p' "$0"; exit 2 ;;
esac
