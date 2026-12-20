#!/bin/bash
# pair.sh TAG COMPILER TREE CRATES: builds CRATES (aarch64-macos, link, mac-link) twice at the same time, under
# one hold of the build slot .buildlock-c: the old route (HEAD's selfbuild.py, three processes a crate) into
# TAG-old, and the new one (the clone's selfbuild.py, interface --codegen-output) into TAG-new, 2 processes each.
set -uo pipefail
S=/Volumes/StorSSD/rattle/scratch/speed1
tag=$1 cc=$2 tree=$3 crates=$4
SLOT=/Volumes/StorSSD/rattle/.buildlock-c
until mkdir "$SLOT" 2>/dev/null; do sleep 5; done
trap 'kill ${old:-} ${new:-} 2>/dev/null; rmdir "$SLOT" 2>/dev/null' EXIT
trap 'exit 130' INT TERM
echo "slot taken $(date)"
run() {  # run ROUTE SELFBUILD
  local start=$(date +%s)
  /usr/bin/time -l nice -n 10 python3 "$2" build --rattle "$tree" --crates "$crates" --stage1 "$cc" \
    --store "$S/$tag-$1" --compile-target aarch64-macos --jobs 2 --link --mac-link "$S/$tag-$1.exe/bootstrap" \
    > "$S/$tag-$1.out" 2> "$S/$tag-$1.err"
  local st=$?
  echo "exit $st wall $(( $(date +%s) - start )) s" >> "$S/$tag-$1.out"
}
run old "$S/base/rattle/tools/arm64-port/W6.3/selfbuild.py" & old=$!
run new "$tree/tools/arm64-port/W6.3/selfbuild.py" & new=$!
wait $old; wait $new
echo "done $(date)"
