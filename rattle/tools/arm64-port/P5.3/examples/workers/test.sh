#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# test.sh EXE: runs the pool at several sizes, from 1 thread to 64 (far more threads than cores, so they
# contend for the lock and the channels), five times at 16, and checks each run's own verdict.
set -uo pipefail
exe=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
fail=0
for run in "1 20000" "2 50000" "8 100000" "16 200000" "16 200000" "16 200000" "16 200000" "16 200000" "64 100000"; do
  set -- $run
  out=$(perl -e 'alarm 120; exec @ARGV' "$exe" "$1" "$2" 2> err.$$); st=$?
  if [ $st = 0 ] && [ "${out%%:*}" = ok ]; then echo "ok: $1 threads, $2 jobs: $out ($(cat err.$$))"
  else echo "FAIL: $1 threads, $2 jobs: exit $st: $out $(cat err.$$)"; fail=1; fi
done
rm -f err.$$
exit $fail
