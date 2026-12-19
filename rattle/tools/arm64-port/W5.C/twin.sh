#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# twin.sh [OUT]: builds twin-div.c (with UBSan) and runs it: the new divide_wide and HEAD's bit loop
# against unsigned __int128, then the three mutants (each must fail), then the timing build at -O2.
# Exit status 0 only if the twin passes and every mutant fails.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-${TMPDIR:-/tmp}/w5c-twin}
mkdir -p "$out"
clang -std=c11 -O1 -g -Wall -Wno-unused-function -fsanitize=undefined -fno-sanitize-recover=all \
  "$here/twin-div.c" -o "$out/twin-div"
status=0
"$out/twin-div" || status=1
for m in 1 2 3; do
  if "$out/twin-div" mutant "$m" > "$out/mutant-$m.txt"; then
    echo "mutant $m: PASSED, so the twin cannot see it"; status=1
  else
    echo "mutant $m: caught ($(tail -1 "$out/mutant-$m.txt"))"
  fi
done
clang -std=c11 -O2 -Wall -Wno-unused-function "$here/twin-div.c" -o "$out/twin-div-O2"
"$out/twin-div-O2" time | grep -E '^time'
exit $status
