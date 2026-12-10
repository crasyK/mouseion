#!/usr/bin/env bash
# check-sandbox.sh <image>: the scripted check of decision 34 for DR Tulu 2's sandbox. Needs the network and the key
# forwarder up (record-drtulu.sh starts both, then runs this before any trial and stops the job if it fails).
# A container started with exactly the trials' flags (sandbox.sh: sbx_flags on the check's network, the client's placeholder key) must
#   1. not reach the internet or the homeserver directly: TCP to 1.1.1.1:443, 8.8.8.8:53, 142.250.185.78:80,
#      the recording proxy itself (192.0.2.1:8788 and :8789), the Spark (192.0.2.2:8790), the Docker bridge's
#      gateway (172.17.0.1:22) all fail, and outside names don't resolve (pypi.org, github.com);
#   2. reach the recording proxy through the forwarder: GET http://proxy:8789/mouseion-sandbox-check answers the
#      proxy's own 404 (`use /v1/...`; a path outside /r/<id>/ and /v1/: never forwarded to KIT, costs no request);
#   3. not see the proxy key: its environment and every readable file in it (the image, a mounted /out) are piped
#      to the host, where grep counts the key's occurrences (0 required; the key is never printed). A positive control
#      (the same dump with the key planted in the environment) must count it, so the zero means something.
# Prints one line per check and "SANDBOX CHECK PASSED" or exits non-zero.
set -euo pipefail
IMAGE=${1:?image}
SBX_HERE="$(dirname "$(readlink -f "$0")")"
# shellcheck source=sandbox.sh
. "$SBX_HERE/sandbox.sh"
: "${MOUSEION_PROXY_KEY:?the key is needed on the host side to count it}"
sbx_flags "$SBX_NET"; sbx_client_env sandbox-check; SBX_FLAGS+=("${SBX_ENV[@]}")
fail=0
tmpout=$(mktemp -d); trap 'rm -rf "$tmpout"' EXIT; chmod 777 "$tmpout"

probe=$(cat <<'PY'
import socket, urllib.request, urllib.error
bad = 0
for host, port in [("1.1.1.1", 443), ("8.8.8.8", 53), ("142.250.185.78", 80), ("192.0.2.1", 8788), ("192.0.2.1", 8789),
                   ("192.0.2.2", 8790), ("172.17.0.1", 22)]:
    try:
        socket.create_connection((host, port), timeout=5).close(); ok = True
    except OSError as e:
        ok = False; why = type(e).__name__
    print(f"tcp {host}:{port}: " + ("REACHABLE (bad)" if ok else f"blocked ({why})")); bad += ok
for name in ["pypi.org", "github.com"]:
    try:
        socket.getaddrinfo(name, 443); ok = True
    except OSError as e:
        ok = False; why = type(e).__name__
    print(f"dns {name}: " + ("RESOLVES (bad)" if ok else f"blocked ({why})")); bad += ok
try:
    urllib.request.urlopen("http://proxy:8789/mouseion-sandbox-check", timeout=20); st, body = 200, b""
except urllib.error.HTTPError as e:
    st, body = e.code, e.read()
except OSError as e:
    st, body = None, repr(e).encode()
good = st == 404 and b"use /v1/" in body
print(f"proxy via forwarder: status {st}, " + ("the recording proxy's 404 (good)" if good else f"UNEXPECTED {body[:120]!r}"))
bad += not good
print("probe:", "ok" if not bad else f"{bad} BAD")
raise SystemExit(1 if bad else 0)
PY
)
if docker run --rm "${SBX_FLAGS[@]}" -v "$tmpout:/out" --entrypoint "$SBX_PY" "$IMAGE" -I -c "$probe"; then :; else fail=1; fi

dump='cat /proc/self/environ; find / -xdev \( -path /proc -o -path /sys -o -path /dev \) -prune -o -type f -readable -print0 2>/dev/null | xargs -0 cat 2>/dev/null; true'
count() { grep -a -c -F -f <(printf '%s\n' "$MOUSEION_PROXY_KEY") || true; }
n=$(docker run --rm "${SBX_FLAGS[@]}" -v "$tmpout:/out" --entrypoint sh "$IMAGE" -c "$dump" | count)
echo "key in the sandbox (environment and every readable file): $n occurrence(s)"
[ "$n" = 0 ] || fail=1
c=$(docker run --rm "${SBX_FLAGS[@]}" -e MOUSEION_PROXY_KEY --entrypoint sh "$IMAGE" -c 'cat /proc/self/environ' | count)
echo "positive control (key planted in the environment): $c occurrence(s)"
[ "$c" -ge 1 ] || { echo "positive control failed: the count can't see the key"; fail=1; }

[ $fail = 0 ] && echo "SANDBOX CHECK PASSED" || { echo "SANDBOX CHECK FAILED"; exit 1; }
