#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# smoke-core.sh RATTLE STORE OUT: the native `rattle` (link-mac.sh's) runs core's three steps for aarch64-macos,
# as selfbuild ran them with the bootstrap compiler (same options, core has no dependencies), and each output
# is compared with STORE's, with the producing compiler's 16-hex-digit source hash masked (W8.1's comparison).
# Slot .buildlock-c, nice -n 10.
set -uo pipefail
rattle=$1 store=$2 out=$3
M=${M:-/Volumes/StorSSD/rattle/scratch/m4-2}
mkdir -p "$out"
slot=/Volumes/StorSSD/rattle/.buildlock-c
until mkdir "$slot" 2>/dev/null; do sleep 5; done
trap 'rmdir "$slot"' EXIT
key=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["keys"]["core"])' "$M/last-build.build.json")
root=$M/tree/rattle/library/core/src/lib.rt
mask() { python3 -c 'import re,sys; sys.stdout.buffer.write(re.sub(rb"rattle [0-9a-f]{16} ", b"rattle XXXXXXXXXXXXXXXX ", open(sys.argv[1],"rb").read(), count=1))' "$1"; }
for step in interface codegen-interface object; do
  extra=(); [ $step = object ] && extra=(--baseline)
  t=$(date +%s)
  nice -n 10 "$rattle" $step --library-crates core,os,access,heap,global,alloc,std --crate-name core \
    --output "$out/core.$step" "${extra[@]}" --target aarch64-macos "$root" > "$out/$step.log" 2>&1
  st=$?
  ref=$store/crates/core/$key/core.$step
  if [ $st = 0 ] && cmp -s <(mask "$out/core.$step") <(mask "$ref"); then same=same; else same=DIFFERENT; fi
  echo "$step: exit $st, $(( $(date +%s) - t )) s, $(wc -c < "$out/core.$step" 2>/dev/null) bytes, against the bootstrap compiler's (masked): $same"
  head -c 40 "$out/core.$step" | strings | head -1
done
