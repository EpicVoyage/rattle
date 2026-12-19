#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh build|negative|check OUT: 4B.2's end-to-end test of the macOS runtime through the Mach-O
# link path, with no compiler (see app/main.rt).
#
#   build     snapshots the A64 assembler (arm64/encode, arm64/assembler), the real runtime crate
#             (compiler/backend/runtime/src, with its macos_arm64 module) and the app into OUT/tree,
#             with format.rt cut out of compiler/backend/codegen/src/program.rt, and runs stage0
#             (BACKEND=backend-a64) on BASE, by default P3.9's e2e WORK (std .. link), into OUT/app.
#             The caller holds a build slot (tools/arm64-port/4B.2/slot.sh).
#   negative  the same app on OUT/work as BASE, with format.rt's arm changed to a variant that
#             doesn't exist (Starter::Macos); stage0 must refuse it. Also needs a slot.
#   check     no slot: checks the app's words against clang (mains.S), runs OUT/app, which writes
#             t42.o, thello.o and tmap.o, links each with `cc X.o shim.o threads.o -o X`, checks the
#             signature and runs it (42; hello + 42; 42), and links t42.o without threads.o, which
#             must fail.
set -uo pipefail
[ $# = 2 ] || { echo "usage: run.sh build|negative|check OUT" >&2; exit 2; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../../.." && pwd)
scratch=/Volumes/StorSSD/rattle/scratch
mode=$1
out=$(mkdir -p "$2" && cd "$2" && pwd)
note() { echo "$(date '+%F %T') $*" | tee -a "$out/timeline"; }

# program.rt's `enum Format` and `impl Format`, both made pub, with the runtime's Starter in scope.
cut_format() {
  {
    echo "// Cut by tools/arm64-port/4B.2/run.sh out of compiler/backend/codegen/src/program.rt."
    echo "use runtime::Starter;"
    awk '/^\/\/\/ What a link writes\.$/ {on=1} on {print} on && /^impl Format/ {inimpl=1}
      inimpl && /^}$/ {exit}' "$repo/compiler/backend/codegen/src/program.rt" |
      sed 's/^enum Format {/pub enum Format {/; s/^    fn starter(self)/    pub fn starter(self)/'
  } > "$1"
  grep -q '^pub enum Format {' "$1" && grep -q 'pub fn starter(self)' "$1" &&
    grep -q 'Format::MachObject => Starter::' "$1"
}

stage0() { # BASE TREE
  local start=$(date +%s) status
  rm -rf "$out/work" "$out/app" "$out/app.sums.new"
  (cd "$repo" && WORK=$out/work BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 JOBS=${JOBS:-2} \
    ANTT_CACHE_DIR=$out/antt-cache /opt/homebrew/opt/coreutils/libexec/gnubin/timeout 7200 \
    /usr/bin/time -l nice -n 10 /opt/homebrew/bin/bash bootstrap/stage0-cache.sh "$1" \
    "$2/crates" "$out/app") > "$out/build.out" 2> "$out/build.err"
  status=$?
  note "stage0 status $status in $(($(date +%s) - start)) s"
  grep -E 'maximum resident' "$out/build.err" | sed 's/^ */peak rss: /'
  echo "skipped outside core/std/alloc: $(grep -E '^skipped ' "$out/build.err" |
    grep -vE '^skipped [0-9]+ (core|std|alloc)::' | wc -l)"
  grep -E '^skipped ' "$out/build.err" | grep -vE '^skipped [0-9]+ (core|std|alloc)::' | head -20
  return $status
}

case $mode in
  build)
    base=${BASE:-$scratch/w3b-P3.9/e2e/work}
    [ -d "$out/antt-cache" ] || cp -cR "${CACHE:-$scratch/w3b-P3.9/e2e/antt-cache}" "$out/antt-cache"
    tree=$out/tree
    rm -rf "$tree"
    mkdir -p "$tree/arm64" "$tree/app"
    cp -R "$repo/compiler/backend/arm64/encode/src" "$tree/arm64/encode"
    cp -R "$repo/compiler/backend/arm64/assembler/src" "$tree/arm64/assembler"
    cp -R "$repo/compiler/backend/runtime/src" "$tree/runtime"
    cp "$here/app/main.rt" "$tree/app/main.rt"
    cut_format "$tree/app/format.rt" || { note "format.rt: program.rt's Format block not found"; exit 3; }
    cp "$repo/compiler/backend/runtime/darwin/shim.c" "$repo/compiler/backend/runtime/darwin/shim.h" \
      "$repo/compiler/backend/runtime/darwin/threads.c" "$repo/compiler/backend/runtime/darwin/threads.h" "$tree/"
    sed "s|@|$repo|; s|^app .*||" "$repo/tools/arm64-port/P3.9/crates.in" | grep . > "$tree/crates"
    {
      echo "arm64_encode $tree/arm64/encode/lib.rt core std"
      echo "assembler $tree/arm64/assembler/lib.rt core arm64_encode limits object std"
      echo "runtime $tree/runtime/lib.rt core object assembler base goal_lemmas limits std"
      echo "app $tree/app/main.rt core base link object pool runtime std"
    } >> "$tree/crates"
    (cd "$tree" && find . -type f -print0 | sort -z | xargs -0 shasum -a 256) > "$out/tree.sums"
    stage0 "$base" "$tree" || { grep -v '^skipped ' "$out/build.err" | tail -25; exit 1; }
    file "$out/app"
    ;;
  negative)
    [ -f "$out/work/sums" ] || { echo "run.sh negative: run build first (OUT/work/sums)" >&2; exit 2; }
    neg=$out/negative
    rm -rf "$neg" && mkdir -p "$neg"
    /bin/cp -cR "$out/work" "$neg/base"
    [ -d "$neg/antt-cache" ] || /bin/cp -cR "$out/antt-cache" "$neg/antt-cache"
    # Only the app differs, so the other crates keep their steps (same paths, same files).
    mkdir -p "$neg/tree"
    cp -R "$out/tree/app" "$neg/tree/app"
    perl -pi -e 's/Format::MachObject => Starter::MacosArm64,/Format::MachObject => Starter::Macos,/' \
      "$neg/tree/app/format.rt"
    grep -q 'Starter::Macos,' "$neg/tree/app/format.rt" || exit 3
    sed "s|^app $out/tree/app/|app $neg/tree/app/|" "$out/tree/crates" > "$neg/tree/crates"
    grep -q "^app $neg/tree/app/main.rt" "$neg/tree/crates" || exit 3
    out=$neg stage0 "$neg/base" "$neg/tree"
    status=$?
    grep -v '^skipped ' "$neg/build.err" | grep -iE 'error|unknown|unresolved|no variant|Macos' | head -5
    [ $status != 0 ] && { note "negative: refused, as it must be"; exit 0; }
    note "negative: FAIL, the unknown variant was accepted"
    exit 1
    ;;
  check)
    cd "$out" || exit 2
    tree=$out/tree
    fail() { note "FAIL: $*"; exit 1; }
    # The app's words against clang's.
    clang -arch arm64 -c "$here/mains.S" -o mains.o || fail "clang mains.S"
    clang_words=$(otool -t mains.o | python3 -I -c '
import sys
words = []
for line in sys.stdin.read().splitlines()[2:]:
    words += ["0x" + w for w in line.split()[1:]]
print(" ".join(words))')
    app_words=$(python3 -I -c '
import re, sys
text = open(sys.argv[1]).read()
words = []
for name in ("RET42", "HELLO", "MAPPER"):
    body = re.search(r"^const " + name + r": \[u32; \d+\] = \[(.*?)\];", text, re.S | re.M).group(1)
    words += re.findall(r"0x[0-9a-f]{8}", body)
print(" ".join(words))' "$tree/app/main.rt")
    [ -n "$clang_words" ] && [ "$clang_words" = "$app_words" ] ||
      fail "words differ: clang [$clang_words] app [$app_words]"
    note "words: the app's 23 words equal clang's"
    # Negative control of that comparison: one word changed must be caught.
    [ "$(echo "$app_words" | sed 's/0xd2800546/0xd2800547/')" != "$clang_words" ] ||
      fail "the word comparison can't see a change"

    file app | tee -a timeline
    codesign -v app || fail "codesign -v app"
    rm -f t42.o thello.o tmap.o t42 thello tmap t42-nothreads
    ./app > app.stdout 2> app.stderr
    status=$?
    cat app.stdout
    [ $status = 0 ] || fail "app exited $status ($(cat app.stderr))"
    clang -arch arm64 -Wall -Werror -O2 -c "$tree/shim.c" -o shim.o || fail "shim.c"
    clang -arch arm64 -Wall -Werror -O2 -c "$tree/threads.c" -o threads.o || fail "threads.c"
    for t in t42 thello tmap; do
      # (Whole outputs first: with pipefail, grep -q would make the writer's SIGPIPE a failure.)
      head=$(od -An -v -t x4 -N 16 $t.o | tr -s ' ')
      [[ $head =~ ^\ *feedfacf\ 0100000c\ 00000000\ 00000001\ *$ ]] || fail "$t.o is not an arm64 MH_OBJECT ($head)"
      nm -m $t.o > $t.nm
      grep -q ') external _main$' $t.nm || fail "$t.o doesn't define _main"
      cc -arch arm64 $t.o shim.o threads.o -o $t > $t.ld 2>&1 || fail "cc $t: $(cat $t.ld)"
      codesign -v $t || fail "codesign -v $t"
      ./$t > $t.stdout 2> $t.stderr
      status=$?
      note "$t: exit $status, stdout '$(cat $t.stdout)'"
      [ $status = 42 ] || fail "$t exited $status"
    done
    [ "$(cat thello.stdout)" = "hello from macOS 4B.2" ] || fail "thello printed the wrong text"
    [ -s t42.stdout ] && fail "t42 printed something"
    # Without threads.o the start has no rattle_darwin_start.
    if cc -arch arm64 t42.o shim.o -o t42-nothreads > nothreads.ld 2>&1; then
      fail "t42 linked without threads.o"
    fi
    grep -q '_rattle_darwin_start' nothreads.ld || fail "no threads.o: $(cat nothreads.ld)"
    note "without threads.o: refused, undefined _rattle_darwin_start (as it must be)"
    otool -hv t42.o > t42.hv && tail -1 t42.hv | tee -a timeline
    note "pass"
    ;;
  *) echo "run.sh: no mode $mode" >&2; exit 2 ;;
esac
