#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# link-exec.sh COMPILER STORE NAME OUT [LINK_ARG...]: runs COMPILER's link step on the objects of
# STORE's last build (selfbuild.py's store, in the order its link step uses), for aarch64-macos with
# `--executable --native-object shim.o --native-object threads.o`, so that Rattle itself writes the
# signed executable OUT: no cc, ld or codesign. SHIM_O and THREADS_O name the C objects (default:
# scratch/p5-1/cobj, built once with clang). LINK_ARG... go to the link step (for example
# --threads 4). Prints the wall and the peak RSS; holds no build slot (callers take it).
set -euo pipefail
[ $# -ge 4 ] || { echo "usage: link-exec.sh COMPILER STORE NAME OUT [LINK_ARG...]" >&2; exit 2; }
cc1=$1 store=$2 name=$3 out=$4
shift 4
C=${C:-/Volumes/StorSSD/rattle/scratch/p5-1/cobj}
SHIM_O=${SHIM_O:-$C/shim.o} THREADS_O=${THREADS_O:-$C/threads.o}
objects=$(python3 - "$store" <<'PY'
import json, os, sys
store = sys.argv[1]
build = json.load(open(os.path.join(store, "last-build.json")))
keys = build["keys"]
for name in sorted(keys, key=lambda n: n + ".object"):
    print(os.path.join(store, "crates", name, keys[name], name + ".object"))
PY
)
for o in $objects; do [ -f "$o" ] || { echo "error: no object $o" >&2; exit 1; }; done
rm -f "$out"
start=$(python3 -c 'import time; print(time.time())')
/usr/bin/time -l nice -n 10 "$cc1" link --library-crates core,os,access,heap,global,alloc,std --crate-name "$name" \
  --output "$out" --unproved --target aarch64-macos --executable --native-object "$SHIM_O" --native-object "$THREADS_O" \
  "$@" $objects 2> "$out.time"
python3 -c "import time,sys; print('link-exec %s: %.2f s wall' % (sys.argv[1], time.time() - float(sys.argv[2])))" "$out" "$start"
grep -E "maximum resident set size|real" "$out.time" | sed 's/^ */  /'
codesign -v "$out"
