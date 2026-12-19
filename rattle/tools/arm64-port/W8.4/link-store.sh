#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# link-store.sh COMPILER STORE OUT: runs COMPILER's link step (--target aarch64-macos --unproved) on every
# object of a selfbuild store's last build, in the order selfbuild.py's link gives them (by name), as
# selfbuild.py --link does, but with any compiler: W6.1's native stage 1 on C2's objects, for one. Takes the
# build slot .buildlock-i while it runs.
set -euo pipefail
[ $# = 3 ] || { echo "usage: link-store.sh COMPILER STORE OUT" >&2; exit 2; }
cc1=$1 store=$2 out=$3
SLOT=${SLOT:-/Volumes/StorSSD/rattle/.buildlock-i}
objs=()
while read -r o; do objs+=("$o"); done < <(python3 -c '
import json, sys
s = sys.argv[1]; k = json.load(open(s + "/last-build.json"))["keys"]
for n in sorted(k, key=lambda n: n + ".object"):
    print("%s/crates/%s/%s/%s.object" % (s, n, k[n], n))' "$store")
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'rmdir "$SLOT" 2>/dev/null || true' EXIT
mkdir -p "$(dirname "$out")"
cd "$(dirname "$out")"
nice -n 10 "$cc1" link --library-crates core,os,access,heap,global,alloc,std --crate-name bootstrap \
  --output "$out" --unproved --target aarch64-macos "${objs[@]}"
