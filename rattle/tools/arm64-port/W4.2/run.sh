#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh OUT: W4.2's checks of compiler/backend/link/src/relink/image.rt for the arm64 macOS port.
#
# 1. check_unreached.py: the relinker, so image.rt, isn't reached for aarch64-macos (P3.9's switch).
#    Negative controls: three edited copies of program.rt and executable.rt, which reach it, must fail.
# 2. stage0 with BACKEND=backend-a64 builds app/main.rt (the link crate's relink tests and W4.2's own
#    checks) on BASE, into OUT/app: a native arm64 program. Negative control first: the same app with a
#    type error must not build.
# 3. OUT/app runs in OUT (it prints `ok NAME` per test), and check.py reads the files it wrote.
#    Negative controls: check.py on damaged copies must fail.
#
# BASE: a WORK that has core..link built with backend-a64 (default P3.9's scratch/w3b-P3.9/e2e/work,
# which stage0-cache.sh only reads). CACHE: the antt cache (default OUT/antt-cache, a clone of P3.9's).
# Lock: the side slot .buildlock-b with JOBS=1 when free+inactive+speculative >= 18e9 bytes, or the
# main slot .buildlock with JOBS=2, whichever is free first; released on every exit. SKIP_BUILD=1 reuses
# OUT/app. SKIP_BREAK=1 skips the build's negative control, BREAK_ONLY=1 runs only it.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../../.." && pwd)
scratch=/Volumes/StorSSD/rattle/scratch
[ $# = 1 ] || { echo "usage: run.sh OUT" >&2; exit 2; }
out=$(mkdir -p "$1" && cd "$1" && pwd)
base=${BASE:-$scratch/w3b-P3.9/e2e/work}
cache=${CACHE:-$out/antt-cache}
log=$out/timeline
note() { echo "$(date '+%F %T') $*" | tee -a "$log" >&2; }
free_bytes() {
  vm_stat | awk '/Pages free|Pages inactive|Pages speculative/ { gsub(/\./, "", $NF); s += $NF }
    END { printf "%.0f\n", s * 16384 }'
}
fail=0

# 1. Static reachability, with negative controls.
nice -n 10 python3 -I "$here/check_unreached.py" > "$out/unreached.out"; st=$?
note "check_unreached: status $st ($(tail -1 "$out/unreached.out"))"; [ $st = 0 ] || fail=1
neg=$out/negative; mkdir -p "$neg"
sed 's/Format::MachObject => whole_mach_object(&objects, pool),/Format::MachObject => self.relinker.link_shared(\&objects, pool),/' \
  "$repo/compiler/backend/codegen/src/program.rt" > "$neg/program-relinks.rt"
sed 's/matches!(self.format, Format::Elf)/true/' "$repo/compiler/backend/codegen/src/program.rt" > "$neg/program-patches.rt"
sed 's/Program::new_mach_object(name, limits, config)/Program::new(name, limits, config)/' \
  "$repo/compiler/cli/rattle/src/build/executable.rt" > "$neg/executable-elf.rt"
for args in "--program $neg/program-relinks.rt" "--program $neg/program-patches.rt" "--executable $neg/executable-elf.rt"; do
  nice -n 10 python3 -I "$here/check_unreached.py" $args > "$neg/out" 2>&1; st=$?
  note "check_unreached $args: status $st (must not be 0): $(grep FAIL "$neg/out" | head -1)"
  [ $st != 0 ] || fail=1
done

# stage0.sh rewrites build/ of the tree it runs in (bootstrap/mounts/generate.sh), so two runs in one
# tree race on build/x86-model.new. So stage0 runs in a private snapshot, OUT/tree/rattle, an APFS clone
# of this repository, next to links to antt and x86-model. The crates still come from this repository, so
# their roots and the base's sums stay the same. TREE=repo runs in this repository instead.
snapshot() {
  tree=$out/tree/rattle
  [ "${TREE:-}" = repo ] && { tree=$repo; return; }
  [ -d "$tree" ] && return
  mkdir -p "$out/tree"
  ln -sfn /Volumes/StorSSD/rattle/antt "$out/tree/antt"
  ln -sfn /Volumes/StorSSD/rattle/x86-model "$out/tree/x86-model"
  cp -cR "$repo" "$tree" || exit 2
  note "snapshot $tree made"
}

stage0() { # CRATES OUTPUT WORK JOBS
  rm -rf "$3"
  ( cd "$tree" && JOBS=$4 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=$cache WORK=$3 \
      nice -n 10 /usr/bin/time -l /opt/homebrew/bin/bash bootstrap/stage0-cache.sh "$base" "$1" "$2" )
}

build() {
  local lock jobs status
  local side=/Volumes/StorSSD/rattle/.buildlock-b main=/Volumes/StorSSD/rattle/.buildlock
  note "waiting for a lock slot"
  while :; do
    if [ "$(free_bytes)" -ge 18000000000 ] && mkdir "$side" 2>/dev/null; then lock=$side jobs=1; break; fi
    if mkdir "$main" 2>/dev/null; then lock=$main jobs=2; break; fi
    sleep 30
  done
  trap "rmdir '$lock' 2>/dev/null; echo \"\$(date '+%F %T') lock $lock released (trap)\" >> '$log'" EXIT
  note "lock $lock taken, JOBS=$jobs, free $(free_bytes)"
  [ -d "$cache" ] || cp -cR "$scratch/w3b-P3.9/e2e/antt-cache" "$cache"
  snapshot
  sed "s|@|$repo|" "$here/crates.in" > "$out/crates"

  if [ -z "${SKIP_BREAK:-}" ]; then
    mkdir -p "$out/broken/app"
    # main ends in `load_alignment_gate()`, which is (), not u8. stage0 checks only what main reaches, so
    # the error has to be in main itself.
    perl -0pe 's/\n    0\n\}\n\z/\n    load_alignment_gate()\n}\n/ or die "no end of main"' "$here/app/main.rt" \
      > "$out/broken/app/main.rt" || exit 2
    sed "s|@/tools/arm64-port/W4.2/app/main.rt|$out/broken/app/main.rt|; s|@|$repo|" "$here/crates.in" > "$out/broken/crates"
    local start=$(date +%s)
    stage0 "$out/broken/crates" "$out/broken/app.bin" "$out/broken/work" $jobs > "$out/broken/build.out" 2> "$out/broken/build.err"
    status=$?
    note "negative control (a type error): stage0 status $status (must not be 0), wall $(( $(date +%s) - start )) s"
    [ $status != 0 ] || fail=1
    if [ -n "${BREAK_ONLY:-}" ]; then rmdir "$lock"; trap - EXIT; note "lock $lock released"; exit $fail; fi
  fi

  local start=$(date +%s)
  stage0 "$out/crates" "$out/app" "$out/work" $jobs > "$out/build.out" 2> "$out/build.err"
  status=$?
  note "stage0 status $status, wall $(( $(date +%s) - start )) s"
  rmdir "$lock"; trap - EXIT
  note "lock $lock released"
  return $status
}

if [ -z "${SKIP_BUILD:-}" ]; then build || { note "build failed"; exit 1; }; fi
cd "$out"
file app | tee -a "$log"
rm -f whole.elf patched.elf patches.txt
/usr/bin/time -l ./app > app.stdout 2> app.stderr; st=$?
cat app.stdout
note "app status $st, $(grep -c '^ok ' app.stdout) ok lines, max RSS $(awk '/maximum resident/ {print $1}' app.stderr)"
[ $st = 0 ] && grep -q '^all 15 passed$' app.stdout || fail=1

nice -n 10 python3 -I "$here/check.py" "$out" | tee check.out; st=${PIPESTATUS[0]}
note "check.py: status $st"; [ $st = 0 ] || fail=1
# Negative controls: the build id patch moved by one byte, and a load alignment of 16 KiB.
mkdir -p "$neg/bad-id" "$neg/bad-align"
cp whole.elf patched.elf "$neg/bad-id/"
awk 'NR == n { $1 = $1 + 1 } { print }' n="$(wc -l < patches.txt)" patches.txt > "$neg/bad-id/patches.txt"
cp patched.elf patches.txt "$neg/bad-align/"
python3 -I - whole.elf "$neg/bad-align/whole.elf" <<'EOF'
import struct, sys
elf = bytearray(open(sys.argv[1], "rb").read())
phoff, = struct.unpack_from("<Q", elf, 32)
phentsize, phnum = struct.unpack_from("<HH", elf, 54)
for i in range(phnum):
    at = phoff + i * phentsize
    if struct.unpack_from("<I", elf, at)[0] == 1:
        struct.pack_into("<Q", elf, at + 48, 16384)
open(sys.argv[2], "wb").write(elf)
EOF
for d in bad-id bad-align; do
  nice -n 10 python3 -I "$here/check.py" "$neg/$d" > "$neg/$d.out"; st=$?
  note "check.py on $d: status $st (must not be 0): $(grep FAIL "$neg/$d.out" | head -1)"
  [ $st != 0 ] || fail=1
done
if [ $fail = 0 ]; then note "pass"; else note "FAIL"; fi
exit $fail
