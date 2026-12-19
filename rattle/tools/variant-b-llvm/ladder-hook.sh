#!/bin/bash
# ladder-hook.sh CRATES OUTPUT: tools/arm64-ladder/run.sh's compiler hook for variant B. The library
# crates' MIR is made once ($LIBMIR, by `rattle mir` of the native compiler); for each other crate
# of CRATES (stage0's list: name, root, the crates it uses) this runs the native compiler's
# interface step (with --codegen-output) and its mir step, then lowers every crate's MIR through
# mir2ll.py and LLVM (build.sh) and links the executable with rt/.
#   tools/arm64-ladder/run.sh -c CATALOG -r m1.1,m1.2,m1.3,m1.4 -- tools/variant-b-llvm/ladder-hook.sh
# Variables: COMPILER (native Rattle compiler), WORK (variant B's work folder: iface/ and lib/),
# OPT (O0..O3, default O1), MIR2LL_FLAGS, MIRDEC_CACHE (default WORK/cache).
# It holds no build slot: run-ladder.sh holds .buildlock-j around the whole rung.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
manifest=$1 output=$2
W=${WORK:-/Volumes/StorSSD/rattle/scratch/variant-b/work}
COMPILER=${COMPILER:-/Volumes/StorSSD/rattle/scratch/variant-b/bin/bootstrap}
export MIRDEC_CACHE=${MIRDEC_CACHE:-$W/cache}
folder=${LADDER_DIR:-$(dirname "$output")}
mkdir -p "$folder/vb"
libs="core os access heap global alloc std"
ifaces=$folder/vb/iface
mkdir -p "$ifaces"
for l in $libs; do ln -sf "$W/iface/$l.interface" "$ifaces/$l.interface"; ln -sf "$W/iface/$l.codegen-interface" "$ifaces/$l.codegen-interface"; done
mirs=()
while read -r name root deps; do
  [ -n "$name" ] || continue
  if [[ " $libs " == *" $name "* ]]; then
    mirs+=("$W/lib/$name.mir")
    continue
  fi
  args=()
  for d in ${deps//,/ }; do
    args+=(--interface "$ifaces/$d.interface" --codegen-interface "$ifaces/$d.codegen-interface")
  done
  common=(--library-crates core,os,access,heap,global,alloc,std --crate-name "$name" --target aarch64-macos)
  if ! grep -q "^$name " <(tail -n 1 "$manifest"); then
    nice -n 10 "$COMPILER" interface "${common[@]}" --output "$ifaces/$name.interface" \
      --codegen-output "$ifaces/$name.rtc" ${args[@]+"${args[@]}"} "$root" >&2 ||
      { echo "error: interface of $name failed" >&2; exit 1; }
    ln -sf "$name.rtc" "$ifaces/$name.codegen-interface"   # the compiler wants .rtc; the rest, one name
  fi
  nice -n 10 "$COMPILER" mir "${common[@]}" --output "$folder/vb/$name.mir" ${args[@]+"${args[@]}"} "$root" >&2 ||
    { echo "error: mir of $name failed" >&2; exit 1; }
  mirs+=("$folder/vb/$name.mir")
done < <(sed 's/[[:space:]]\{1,\}/ /g' "$manifest")
"$here/build.sh" "$folder/vb/prog" macos-arm64 "${OPT:-O1}" "${mirs[@]}" >&2 || { echo "error: build.sh failed" >&2; exit 1; }
python3 - "$folder/vb/prog.report.json" >&2 <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
print("variant-b: %d functions lowered, %d unsupported" % (r["functions"], len(r["unsupported"])))
for k, v in sorted(r["unsupported"].items())[:20]:
    print("variant-b: unsupported %s: %s" % (k, v))
PY
cp "$folder/vb/prog" "$output"
