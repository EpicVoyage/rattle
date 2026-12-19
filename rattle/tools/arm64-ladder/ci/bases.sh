#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# bases.sh OUT [core|std]...: makes the base WORK folders the ladder's compiler command
# (m2/stage0-a64.sh) reuses, OUT/base-core (core) and OUT/base-std (core, os, access, global, alloc,
# heap, std), each by compiling a small app with stage0 and BACKEND=backend-a64 and running it.
# For GitHub Actions (arm64-ladder.yml); locally the bases live in scratch/. JOBS as for stage0.

set -euo pipefail
[ $# -ge 1 ] || { echo "usage: bases.sh OUT [core|std]..." >&2; exit 2; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../../.." && pwd)
out=$1; shift
mkdir -p "$out" && out=$(cd "$out" && pwd)
[ $# -gt 0 ] || set -- core std
L=$repo/library
for which in "$@"; do
  crates=$out/$which.crates
  case $which in
    core) printf 'core %s\napp %s core\n' "$L/core/src/lib.rt" "$here/base-core/main.rt" > "$crates"
          want_status=42 want_out= ;;
    std) printf '%s\n' "core $L/core/src/lib.rt" "os $L/os/src/lib.rt core" "access $L/access/src/lib.rt core os" \
           "global $L/global/src/lib.rt core" "alloc $L/alloc/src/lib.rt core global" \
           "heap $L/heap/src/lib.rt core access os" "std $L/std/src/lib.rt core access alloc global heap os" \
           "app $here/base-std/main.rt core std" > "$crates"
         want_status=0 want_out="hello std" ;;
    *) echo "bases.sh: unknown base $which" >&2; exit 2 ;;
  esac
  base=$out/base-$which
  if [ -f "$base/sums" ]; then echo "bases.sh: $base is there"; continue; fi
  rm -rf "$base" "$out/$which.bin"
  start=$SECONDS
  BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 JOBS=${JOBS:-2} \
    bash "$repo/bootstrap/stage0-cache.sh" "$base" "$crates" "$out/$which.bin"
  set +e; got=$("$out/$which.bin"); status=$?; set -e
  echo "bases.sh: base-$which in $((SECONDS - start)) s; the app exits $status, prints '$got'"
  [ "$status" = "$want_status" ] && [ "$got" = "$want_out" ] || { echo "bases.sh: wanted $want_status, '$want_out'" >&2; exit 1; }
done
