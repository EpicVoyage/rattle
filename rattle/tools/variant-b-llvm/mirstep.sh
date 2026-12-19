#!/bin/bash
# mirstep.sh OUT.mir NAME ROOT [DEP...]: the native compiler's `mir` step for one crate, given the
# interface and codegen interface of each dependency in $IFACE (default: the work folder's iface/).
# COMPILER is the native Rattle compiler (stage 2, sha256 ed04ae30...). No build slot here: callers
# hold one (bin/slot.sh, or the ladder hook).
set -euo pipefail
out=$1 name=$2 root=$3; shift 3
W=${WORK:-/Volumes/StorSSD/rattle/scratch/variant-b/work}
COMPILER=${COMPILER:-/Volumes/StorSSD/rattle/scratch/variant-b/bin/bootstrap}
IFACE=${IFACE:-$W/iface}
args=()
for d in "$@"; do
  args+=(--interface "$IFACE/$d.interface" --codegen-interface "$IFACE/$d.codegen-interface")
done
exec nice -n 10 "$COMPILER" mir --library-crates core,os,access,heap,global,alloc,std --crate-name "$name" \
  --target aarch64-macos --output "$out" ${args[@]+"${args[@]}"} "$root"
