#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh MODE...: W5.B's checks (C calls on Mach-O: Apple adapters, Mach-O exports, the hosted Mach-O link).
# Everything runs natively on the Mac under nice, with stage0 (BACKEND=backend-a64, SKIP_BACKEND_PROOF=1,
# JOBS=2) in a private snapshot of this repository, holding a build slot only while stage0 runs.
#
#   snap       (re)makes the snapshot OUT/snap/rattle, an APFS clone of this repository with links to antt and
#              x86-model, so that stage0 writes only the snapshot's build/ and the sources stay fixed for a run
#   front      the real crates, front end only: P3.6's x86 crate list up to `types` (kept from P3.6's WORK),
#              then foreign, link, adapters, runtime, hosted (the snapshot's, so W5.B's edits) and
#              front/app. Passes if stage0 succeeds and skips no item of those crates.
#   front-neg  the same on front's WORK, with a type error in an edited line of adapters/src/code.rt and of
#              link/src/macho/symbols.rt: each must show up as a skip (negative control)
#   e2e        make_tree.py e2e lays out the A64 test (see e2e/app/main.rt) on P3.9's e2e WORK; stage0
#              builds e2e/app, a native arm64 program that writes Mach-O objects with the real adapters,
#              hosted runtime and writer. MUTANT=code adds a type error to adapters/code.rt, which must
#              show up as a skip (negative control). FROM names another base WORK.
#   e2e-run    no slot: runs e2e's app, links its objects through P3.9/link.sh with clang's C
#              (e2e/c/driver.c) and runs them, against the C twin (e2e/c/twin.c) built by clang alone;
#              with the negative controls: P4.1's own adapter, an export made local, an altered line
#   x86        make_tree.py x86: git HEAD's adapters next to the new ones on the x86 assembler; stage0
#              builds x86/app, which runs here and compares System V adapters byte for byte (and Apple's,
#              which must differ: negative control)
#   parse      stage0's syntax step on the edited files of crates that no stage0 run here type-checks
#              (codegen's program.rt and lib.rt, cli's steps.rt, build.rt, schedule.rt), then again with a
#              syntax error, which must fail
#
# OUT is /Volumes/StorSSD/rattle/scratch/w5-W5.B unless OUT is set.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../../.." && pwd)
root=/Volumes/StorSSD/rattle
scratch=$root/scratch
out=${OUT:-$scratch/w5-W5.B}
snap=$out/snap/rattle
mkdir -p "$out"
log=$out/timeline
note() { echo "$(date '+%F %T') $*" | tee -a "$log" >&2; }

lock=
take_slot() {
  note "waiting for a build slot"
  while :; do
    for s in .buildlock-b .buildlock-d .buildlock-e; do
      if mkdir "$root/$s" 2>/dev/null; then lock=$root/$s; break 2; fi
    done
    sleep 15
  done
  trap 'release_slot; exit 143' INT TERM
  trap 'release_slot' EXIT
  note "slot $lock taken"
}
release_slot() {
  if [ -n "$lock" ]; then rmdir "$lock" 2>/dev/null; note "slot $lock released"; lock=; fi
  trap - EXIT INT TERM
}

# stage0 NAME BASE CRATES: one stage0-cache.sh run in the snapshot, into OUT/NAME/{app,work}, under a slot.
stage0() {
  local name=$1 base=$2 crates=$3 start status
  local dir=$out/$name cache=$out/antt-cache-${4:-std}
  mkdir -p "$dir"
  [ -d "$cache" ] || /bin/cp -cR "${CACHE:-$scratch/w3b-P3.9/e2e/antt-cache}" "$cache"
  rm -rf "$dir/work" "$dir/app" "$dir/app.sums.new"
  take_slot
  start=$(date +%s)
  (cd "$snap" && JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 ANTT_CACHE_DIR=$cache WORK=$dir/work \
    nice -n 10 /usr/bin/time -l /opt/homebrew/opt/coreutils/libexec/gnubin/timeout 10800 \
    /opt/homebrew/bin/bash bootstrap/stage0-cache.sh "$base" "$crates" "$dir/app" \
    > "$dir/stage0.out" 2> "$dir/stage0.err")
  status=$?
  release_slot
  note "$name: stage0 status $status, wall $(($(date +%s) - start)) s, $(grep -c '^skipped ' "$dir/stage0.err") skips"
  grep -E 'maximum resident' "$dir/stage0.err" | sed 's/^ */peak rss: /' >> "$log"
  return $status
}

# The skips in crates other than core, std and alloc.
own_skips() {
  grep -E '^skipped ' "$1" | grep -vE '^skipped [0-9]+ (core|std|alloc)::' || true
}

front_crates() { # SRC (a folder with foreign, link, adapters, runtime, hosted sources) OUT
  {
    sed -n '1,/^types /p' "$here/../P3.6/crates-x86"
    local r=$1
    echo "foreign $r/compiler/backend/abi/ffi/foreign/src/lib.rt core base encoding goal_lemmas limits mir types std"
    echo "link $r/compiler/backend/link/src/lib.rt core object base goal_lemmas std_lemmas limits pool std"
    echo "adapters $r/compiler/backend/abi/ffi/adapters/src/lib.rt core foreign layout object assembler base encoding goal_lemmas limits mir std"
    echo "runtime $r/compiler/backend/runtime/src/lib.rt core object assembler base goal_lemmas limits std"
    echo "hosted $r/compiler/backend/abi/ffi/hosted/src/lib.rt core adapters assembler base goal_lemmas limits object runtime std"
    echo "app $here/front/app/main.rt core adapters std"
  } > "$2"
}

status=0
for mode in "$@"; do
  case $mode in
    snap)
      rm -rf "$out/snap"
      mkdir -p "$out/snap"
      ln -sfn "$root/antt" "$out/snap/antt"
      ln -sfn "$root/x86-model" "$out/snap/x86-model"
      /bin/cp -cR "$repo" "$snap" || exit 2
      (cd "$repo" && git diff HEAD -- compiler tools/arm64-port/P3.9 | shasum -a 256) > "$out/snap.diff-sum"
      note "snapshot $snap made (diff sum $(cut -c1-16 "$out/snap.diff-sum"))"
      ;;
    front)
      [ -d "$snap" ] || { note "no snapshot: run.sh snap first"; exit 2; }
      front_crates "$snap" "$out/front.crates"
      "$here/sums.sh" "$out/front.crates" "$scratch/w3-P3.6/s0/x86.work" > "$out/front.keep"
      note "front: keeps $(grep -c '^keep' "$out/front.keep") crates of P3.6's x86 WORK"
      CACHE=$root/antt-cache stage0 front "$scratch/w3-P3.6/s0/x86.work" "$out/front.crates" x86
      st=$?
      own_skips "$out/front/stage0.err" > "$out/front/own-skips"
      if [ $st = 0 ] && [ ! -s "$out/front/own-skips" ]; then
        note "front: PASS (no skips outside core/std/alloc)"
      else
        note "front: FAIL (status $st, $(wc -l < "$out/front/own-skips") own skips)"; head "$out/front/own-skips" >&2
        grep -v '^skipped ' "$out/front/stage0.err" | tail -20 >&2
        status=1
      fi
      ;;
    front-neg)
      [ -f "$out/front/work/sums" ] || { note "front-neg: run front first"; exit 2; }
      neg=$out/front-neg/src
      rm -rf "$out/front-neg"
      mkdir -p "$neg/compiler/backend/abi/ffi" "$neg/compiler/backend/link"
      for c in foreign adapters hosted; do /bin/cp -cR "$snap/compiler/backend/abi/ffi/$c" "$neg/compiler/backend/abi/ffi/"; done
      /bin/cp -cR "$snap/compiler/backend/link/src" "$neg/compiler/backend/link/src"
      /bin/cp -cR "$snap/compiler/backend/runtime" "$neg/compiler/backend/runtime"
      perl -pi -e 's/at\(Rbp, KEPT_C_STACK\), R10\)/at(Rbp, KEPT_BYTES), R10)/' "$neg/compiler/backend/abi/ffi/adapters/src/code.rt"
      perl -pi -e 's/table\.defined = defined\.len\(\) as u32;/table.defined = defined.len();/' "$neg/compiler/backend/link/src/macho/symbols.rt"
      grep -q 'at(Rbp, KEPT_BYTES), R10)' "$neg/compiler/backend/abi/ffi/adapters/src/code.rt" &&
        grep -q 'table.defined = defined.len();' "$neg/compiler/backend/link/src/macho/symbols.rt" ||
        { note "front-neg: a mutation wasn't made"; exit 3; }
      front_crates "$neg" "$out/front-neg.crates"
      CACHE=$out/antt-cache-x86 stage0 front-neg "$out/front/work" "$out/front-neg.crates" x86neg
      st=$?
      own_skips "$out/front-neg/stage0.err" > "$out/front-neg/own-skips"
      cat "$out/front-neg/own-skips" >> "$log"
      if grep -q '^skipped [0-9]* adapters::code::apple::' "$out/front-neg/own-skips" &&
        grep -q '^skipped [0-9]* link::macho::symbols::' "$out/front-neg/own-skips"; then
        note "front-neg: PASS, both mutants refused (stage0 status $st)"
      else
        note "front-neg: FAIL, a mutant was accepted (stage0 status $st)"; status=1
      fi
      ;;
    e2e)
      [ -d "$snap" ] || { note "no snapshot: run.sh snap first"; exit 2; }
      name=e2e${MUTANT:+-$MUTANT}
      python3 -I "$here/make_tree.py" e2e "$snap" "$out/$name-tree" || exit 3
      from=${FROM:-$scratch/w3b-P3.9/e2e/work}
      [ -n "${MUTANT:-}" ] && [ -f "$out/e2e/work/sums" ] && from=$out/e2e/work
      "$here/sums.sh" "$out/$name-tree/crates" "$from" > "$out/$name.keep"
      note "$name: keeps $(grep -c '^keep' "$out/$name.keep") crates of $from"
      stage0 "$name" "$from" "$out/$name-tree/crates" std
      st=$?
      own_skips "$out/$name/stage0.err" > "$out/$name/own-skips"
      if [ -n "${MUTANT:-}" ]; then
        if grep -q '^skipped [0-9]* adapters::code::mutant' "$out/$name/own-skips"; then
          note "$name: PASS, the mutant was refused (stage0 status $st)"
        else
          note "$name: FAIL, the mutant was accepted (stage0 status $st)"; status=1
        fi
      elif [ $st = 0 ] && [ ! -s "$out/$name/own-skips" ] && [ -x "$out/$name/app" ]; then
        note "$name: PASS (no skips outside core/std/alloc)"
      else
        note "$name: FAIL (status $st, $(wc -l < "$out/$name/own-skips") own skips)"; head "$out/$name/own-skips" >&2
        grep -v '^skipped ' "$out/$name/stage0.err" | tail -20 >&2
        status=1
      fi
      ;;
    e2e-run)
      [ -x "$out/e2e/app" ] || { note "e2e-run: run e2e first"; status=1; continue; }
      d=$out/e2e-run
      rm -rf "$d"; mkdir -p "$d"
      c=$here/e2e/c
      (cd "$d" && nice -n 10 "$out/e2e/app" > app.stdout 2> app.stderr); st=$?
      note "e2e-run: app status $st: $(tr '\n' ' ' < "$d/app.stdout" | cut -c1-300)"
      [ $st = 0 ] || { status=1; continue; }
      nice -n 10 clang -arch arm64 -O1 -Wall -Werror -c "$c/driver.c" -o "$d/driver.o" &&
        nice -n 10 clang -arch arm64 -O1 -Wall -Werror "$c/twin.c" "$d/driver.o" -o "$d/twin" || { status=1; continue; }
      (cd "$d" && ./twin > twin.stdout); note "e2e-run: twin status $?, $(wc -l < "$d/twin.stdout") lines"
      nm -m "$d/w5b.o" > "$d/w5b.nm"
      want_ext="_main _rattle_fmix _rattle_hfa_bits _rattle_mk24 _rattle_sdl _rattle_sum10 _rattle_twice"
      got_ext=$(awk '!/\(undefined\)/ && / external / {print $NF}' "$d/w5b.nm" | sort | tr '\n' ' ' | sed 's/ $//')
      undef=$(awk '/\(undefined\) external/ {print $NF}' "$d/w5b.nm" | sort | tr '\n' ' ' | sed 's/ $//')
      note "e2e-run: w5b.o defines externals: $got_ext; undefined: $undef"
      [ "$got_ext" = "$want_ext" ] || { note "e2e-run: FAIL, externals aren't $want_ext"; status=1; }
      for v in w5b w5b_p41; do
        if LINK_DIR=$d/link-$v nice -n 10 "$here/../P3.9/link.sh" "$d/$v.o" "$d/$v" "$d/driver.o" > "$d/$v.link" 2>&1; then
          (cd "$d" && /opt/homebrew/opt/coreutils/libexec/gnubin/timeout 20 "./$v" > "$v.stdout" 2> "$v.stderr"); vs=$?
        else
          vs=link-failed
        fi
        if cmp -s "$d/$v.stdout" "$d/twin.stdout"; then same=same; else same=differs; fi
        note "e2e-run: $v status $vs, output $same as the twin's"
        diff "$d/twin.stdout" "$d/$v.stdout" > "$d/$v.diff" 2>&1
        case $v in
          w5b) [ "$vs" = 0 ] && [ $same = same ] || { status=1; head -20 "$d/$v.diff" >&2; tail -5 "$d/$v.link" >&2; } ;;
          w5b_p41) if [ "$vs" = 0 ] && [ $same = same ]; then note "e2e-run: FAIL, P4.1's adapter passed"; status=1;
                   else note "e2e-run: P4.1's adapter fails, as it must"; fi ;;
        esac
      done
      # An export made local: ld must miss it.
      python3 -I "$here/e2e/local_symbol.py" "$d/w5b.o" _rattle_twice "$d/w5b_local.o" &&
        if LINK_DIR=$d/link-local "$here/../P3.9/link.sh" "$d/w5b_local.o" "$d/w5b_local" "$d/driver.o" > "$d/w5b_local.link" 2>&1; then
          note "e2e-run: FAIL, ld linked with _rattle_twice local"; status=1
        else
          note "e2e-run: with _rattle_twice local, ld refuses: $(grep -m1 -i 'undefined\|error' "$d/w5b_local.link")"
        fi
      # The comparison itself: one altered line must differ.
      sed '1s/12/13/' "$d/twin.stdout" > "$d/twin.altered"
      if cmp -s "$d/twin.altered" "$d/w5b.stdout"; then note "e2e-run: FAIL, the altered line went unseen"; status=1;
      else note "e2e-run: an altered line differs, as it must"; fi
      ;;
    x86)
      [ -d "$snap" ] || { note "no snapshot: run.sh snap first"; exit 2; }
      python3 -I "$here/make_tree.py" x86 "$snap" "$out/x86-tree" || exit 3
      "$here/sums.sh" "$out/x86-tree/crates" "$scratch/w3b-P3.9/e2e/work" > "$out/x86.keep"
      stage0 x86 "$scratch/w3b-P3.9/e2e/work" "$out/x86-tree/crates" std
      st=$?
      own_skips "$out/x86/stage0.err" > "$out/x86/own-skips"
      if [ $st != 0 ] || [ -s "$out/x86/own-skips" ] || [ ! -x "$out/x86/app" ]; then
        note "x86: FAIL to build (status $st, $(wc -l < "$out/x86/own-skips") own skips)"; head "$out/x86/own-skips" >&2
        grep -v '^skipped ' "$out/x86/stage0.err" | tail -20 >&2
        status=1; continue
      fi
      (cd "$out/x86" && nice -n 10 ./app > app.stdout 2> app.stderr); st=$?
      note "x86: app status $st: $(tail -2 "$out/x86/app.stdout" | tr '\n' ' ')"
      grep -v '^same ' "$out/x86/app.stdout" | head -20 >&2
      [ $st = 0 ] || status=1
      ;;
    parse)
      for broken in "" 1; do
        p=$out/parse${broken:+-broken}
        rm -rf "$p"; mkdir -p "$p/src/p4b3" "$p/work/src"
        echo "//! The files of W5.B that no stage0 run here type-checks, each parsed on its own." > "$p/src/p4b3/lib.rt"
        cp "$snap/compiler/backend/codegen/src/program.rt" "$p/src/p4b3/program.rt"
        cp "$snap/compiler/backend/codegen/src/lib.rt" "$p/src/p4b3/codegen_lib.rt"
        cp "$snap/compiler/cli/src/steps.rt" "$p/src/p4b3/steps.rt"
        cp "$snap/compiler/cli/rattle/src/build.rt" "$p/src/p4b3/build.rt"
        cp "$snap/compiler/cli/rattle/src/build/schedule.rt" "$p/src/p4b3/schedule.rt"
        [ -z "$broken" ] || echo "fn broken( -> u8 { 1 }" >> "$p/src/p4b3/schedule.rt"
        (cd "$p/work" && P=$p repo=$snap nice -n 10 /opt/homebrew/bin/bash "$here/../4B.3/parse.sh" > "$p/parse.out" 2> "$p/parse.err")
        st=$?
        note "parse${broken:+ with a syntax error}: status $st ($(tail -1 "$p/parse.out"))"
        if [ -z "$broken" ]; then [ $st = 0 ] || status=1; else [ $st != 0 ] || status=1; fi
      done
      ;;
    *)
      echo "run.sh: no mode $mode" >&2; exit 2
      ;;
  esac
done
note "run.sh $*: status $status"
exit $status
