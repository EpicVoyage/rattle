#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# test.sh EXE: starts httpd on a free port, checks each route with curl, then 64 requests at once (16 of them
# to /slow, which takes 200 ms: with 8 workers they must overlap), keep-alive, POST, and /stop.
set -uo pipefail
exe=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
work=$(mktemp -d "${TMPDIR:-/tmp}/httpd.XXXXXX")
"$exe" 0 8 > "$work/out" 2> "$work/err" & server=$!
trap 'kill $server 2>/dev/null; rm -rf "$work"' EXIT
for _ in $(seq 100); do grep -q listening "$work/out" 2>/dev/null && break; sleep 0.1; done
base=http://$(sed -n 's/^listening on \([^ ]*\) .*/\1/p' "$work/out")
fail=0
check() { if [ "$1" = "$2" ]; then echo "ok: $3"; else echo "FAIL: $3"; echo "  got:  $(printf '%q' "$1")"; echo "  want: $(printf '%q' "$2")"; fail=1; fi; }

check "$(curl -s "$base/")" "hello from rattle on macOS" "GET /"
check "$(curl -s "$base/hello/mac")" "hello, mac" "GET /hello/mac"
check "$(curl -s -o /dev/null -w '%{http_code}' "$base/nothing")" "404" "404"
check "$(curl -s --data-binary 'some body bytes' "$base/echo")" "some body bytes" "POST /echo"
check "$(curl -s "$base/" "$base/hello/again" -w '%{num_connects}\n' | tail -n 1)" "0" "keep-alive: the second request reused the connection"

start=$(perl -MTime::HiRes=time -e 'printf "%.3f", time')
for i in $(seq 1 48); do curl -s "$base/hello/$i" > "$work/c$i" & done
for i in $(seq 49 64); do curl -s "$base/slow" > "$work/c$i" & done
wait $(jobs -p | grep -v "^$server$") 2>/dev/null
end=$(perl -MTime::HiRes=time -e 'printf "%.3f", time')
right=0
for i in $(seq 1 48); do [ "$(cat "$work/c$i")" = "hello, $i" ] && right=$((right + 1)); done
for i in $(seq 49 64); do grep -q '^slow done by worker [0-7]$' "$work/c$i" && right=$((right + 1)); done
check "$right" "64" "64 concurrent requests, each answered right"
workers=$(cat "$work"/c49 "$work"/c5[0-9] "$work"/c6[0-4] | sort -u | wc -l | tr -d ' ')
echo "info: the 16 slow requests were served by $workers workers in $(perl -e "printf '%.2f', $end - $start") s"
check "$(perl -e "print $end - $start < 2.5 ? 'overlapped' : 'serial'")" "overlapped" "16 x 200 ms of /slow overlapped (under 2.5 s, not 3.2 s)"
check "$(curl -s "$base/count")" "71" "GET /count after 70 requests"
check "$(curl -s "$base/stop")" "stopping" "GET /stop"
wait $server; st=$?
check "$st $(tail -n 1 "$work/out")" "0 stopped after 72 requests" "the server stopped by itself"
[ -s "$work/err" ] && { echo "stderr:"; cat "$work/err"; }
exit $fail
