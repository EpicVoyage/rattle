#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for mode in baseline quick; do
  args=()
  if [ "$mode" = quick ]; then args+=(--quick); fi
  /opt/homebrew/bin/bash ../../../tools/rattle-mac/build.sh app.crates -o "$work/$mode" "${args[@]}"
  "$work/$mode" > "$work/$mode.txt"
done
cmp "$work/baseline.txt" "$work/quick.txt"
grep -Fx 'C call passed' "$work/quick.txt"
