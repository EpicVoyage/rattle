#!/bin/bash
# selftest.sh CRATE_DIR TESTFILE.rt: builds the cfg crate in CRATE_DIR and a test program TESTFILE (written by
# you, from TASK.md and your own concept's doc comments), links them and runs the program natively on this Mac
# (the arm64-emitting compiler arm64/$(cat arm64/CURRENT)/stage1/bootstrap, --target aarch64-macos). Prints the
# compiler's messages, the program's output and its exit status. No build slot; every run has its own temp
# dir, so many may run at once. About 2 s on an idle machine.
#
# The test file is one .rt file of plain Rattle with a `main`, kept OUTSIDE your crate's src/. It may use
# cfg's public items (`use cfg::value::Table;`), std, and println! in #[unconfined] functions. Example:
#
#   use cfg::value::Table;
#   use cfg::value::Value;
#
#   #[unconfined]
#   fn check(failed: &mut u8, id: u8, name: &str, ok: bool) {
#       if ok { println!("ok {} {}", id, name); } else { println!("FAIL {} {}", id, name); if *failed == 0 { *failed = id; } }
#   }
#
#   #[unconfined]
#   fn main() -> u8 {
#       let mut failed: u8 = 0;
#       let mut t = Table::new();
#       check(&mut failed, 1, "insert_new", t.insert("a", Value::Int(1)).is_none());
#       check(&mut failed, 2, "len", t.len() == 1);
#       failed
#   }
#
# main returns the exit status (a u8). A panic (todo!(), unwrap of None, ...) kills the program with SIGILL
# and a stack overflow with SIGTRAP; the output printed before it is kept, so print one line per check.
#
# Exit: 0 the program exited 0; 1 it exited with another status (printed); 2 usage; 3 TASK.md's constraints
# broken; 4 the crate does not compile; 5 the test file does not compile against it; 6 the program crashed
# (a signal) or timed out (TIMEOUT seconds, default 20); 7 infrastructure (link).
#   KEEP=1  keep the temp dir (its path is printed)
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 2 ] && [ -d "$1" ] && [ -f "$2" ] || { echo "usage: selftest.sh CRATE_DIR TESTFILE.rt" >&2; exit 2; }
dir=$(cd "$1" && pwd)
test=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
case $test in "$dir"/src/*) echo "selftest.sh: keep the test file outside $dir/src (it would count as part of the crate)" >&2; exit 2 ;; esac
export LC_ALL=C MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-13.0}
RULES_ONLY=1 "$here/check.sh" "$dir" || exit 3
ARM64=${ARM64_DIR:-$here/arm64}   # prepare-arm64.sh's output
sha=$(cat "$ARM64/CURRENT" 2>/dev/null) || { echo "selftest.sh: no $ARM64/CURRENT (run prepare-arm64.sh)"; exit 7; }
A=$ARM64/$sha cc=$ARM64/$sha/stage1/bootstrap L=$ARM64/$sha/lib
tmp=$(mktemp -d "${TMPDIR:-/tmp}/cfgself.XXXXXX") || exit 7
if [ "${KEEP:-0}" = 1 ]; then echo "selftest.sh: temp dir $tmp"; else trap 'rm -rf "$tmp"' EXIT; fi
now() { perl -MTime::HiRes=time -e 'printf "%.2f", time'; }
since() { awk -v a="$1" -v b="$(now)" 'BEGIN { printf "%.2f", b - a }'; }
t0=$(now)
cp "$test" "$tmp/main.rt"
common=(--library-crates core,os,access,heap,global,alloc,std --target aarch64-macos
        --interface "$L/core.interface" --codegen-interface "$L/core.codegen-interface"
        --interface "$L/std.interface" --codegen-interface "$L/std.codegen-interface")
step() { # step TAG CMD...
  local tag=$1; shift
  (cd "$tmp" && nice -n 10 "$@") > "$tmp/out" 2>&1
  local st=$?
  sed -e "s|$tmp/main.rt|$(basename "$test")|g" -e "s|$tmp/||g" -e "s|$dir/||g" -e "s|$here/||g" "$tmp/out"
  [ $st = 0 ] || echo "selftest.sh: $tag FAILED (exit $st)"
  return $st
}
r=$dir/src/lib.rt
step "cfg object" "$cc" object "${common[@]}" --crate-name cfg --output "$tmp/cfg.object" --baseline "$r" || exit 4
step "cfg interface" "$cc" interface "${common[@]}" --crate-name cfg --output "$tmp/cfg.interface" "$r" || exit 4
step "cfg codegen-interface" "$cc" codegen-interface "${common[@]}" --crate-name cfg --output "$tmp/cfg.codegen-interface" "$r" || exit 4
step "test object" "$cc" object "${common[@]}" --crate-name selftest --output "$tmp/selftest.object" \
  --interface "$tmp/cfg.interface" --codegen-interface "$tmp/cfg.codegen-interface" --baseline "$tmp/main.rt" || exit 5
step link "$cc" link --library-crates core,os,access,heap,global,alloc,std --target aarch64-macos --crate-name selftest \
  --output "$tmp/selftest.o" --unproved "$L/access.object" "$L/alloc.object" "$tmp/cfg.object" "$L/core.object" \
  "$L/global.object" "$L/heap.object" "$L/os.object" "$tmp/selftest.object" "$L/std.object" || exit 7
step "cc (P3.9 link.sh's link)" cc -arch arm64 "$tmp/selftest.o" "$A/link/shim.o" "$A/link/threads.o" -o "$tmp/selftest" || exit 7
built=$(since $t0)
# alarm survives exec, so the program gets SIGALRM after TIMEOUT seconds.
(cd "$tmp" && perl -e 'alarm shift; exec @ARGV or exit 127' "${TIMEOUT:-20}" "$tmp/selftest") > "$tmp/stdout" 2> "$tmp/stderr"
st=$?
head -c 200000 "$tmp/stdout"
# bash's own report of the signal ("line N: PID Illegal instruction ...") is noise; drop it.
grep -vE ': line [0-9]+: +[0-9]+ ' "$tmp/stderr" > "$tmp/stderr2"
[ -s "$tmp/stderr2" ] && { echo "selftest.sh: stderr:"; head -c 20000 "$tmp/stderr2"; }
total=$(since $t0)
if [ $st -ge 128 ]; then
  sig=$(kill -l $((st - 128)) 2>/dev/null || echo "?")
  last=$(grep -E '^(ok|FAIL) ' "$tmp/stdout" | tail -1)
  echo "selftest.sh: the program was killed by SIG$sig$([ "$sig" = ALRM ] && echo " (timeout ${TIMEOUT:-20} s)")$([ "$sig" = ILL ] && echo " (a panic)")$([ "$sig" = TRAP ] && echo " (a stack overflow)"); the last check printed: ${last:-none} (built in $built s, $total s in all)"
  exit 6
fi
echo "selftest.sh: program exit $st (built in $built s, $total s in all)"
[ $st = 0 ] && exit 0 || exit 1
