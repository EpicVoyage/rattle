#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# sums.sh CRATES BASE: which crates of CRATES a stage0-cache.sh run on BASE would keep. It prints the crate
# lines as stage0-cache.sh's `sums` makes them (without the front line) and marks each `keep` or `REBUILD`:
# from the first line that differs from BASE/sums on, nothing is kept. Light; no build slot.
set -euo pipefail
export LC_ALL=C
source "$(dirname "$0")/../../../bootstrap/mac-env.sh" >/dev/null 2>&1 || true
manifest=$(realpath "$1") base=$2
first=1
while read -r name root dependencies || [ "$name" ]; do
  root=$(cd "$(dirname "$manifest")" && realpath -e --no-symlinks "$root")
  folder=${root%/*}
  line="crate $name $root $dependencies $(cd "$folder" && find . -name '*.rt' -print0 | sort -z |
    xargs -0 sha256sum | sha256sum | sed 's/ .*//')"
  if [ $first = 1 ] && grep -qxF "$line" "$base/sums"; then echo "keep    $name"; else first=0; echo "REBUILD $name"; fi
done < "$manifest"
