#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh [OPTIONS] -- COMPILER [ARGUMENT...]: builds each program of the chosen rungs of catalog.json with
# COMPILER, runs it natively, compares its status and stdout, and prints a pass/fail table and a summary line.
#
# COMPILER is called as stage0.sh is, with two more arguments:
#     COMPILER [ARGUMENT...] CRATES OUTPUT
# CRATES is stage0's list (a crate's name, its absolute root, the earlier crates it uses; core first, the
# program last), and OUTPUT the executable to write. It also gets these variables:
#     LADDER_ID LADDER_ORDER LADDER_RUNG  the program's catalog id, place and rung
#     LADDER_DIR                          the program's own folder under the work folder (a place for WORK=)
#     LADDER_ROOT LADDER_CRATE            the program's root file and crate name (the last line of CRATES)
#     LADDER_PROVED LADDER_NEEDS          its `proved` attribute (1/0) and its needs, comma-separated
#     LADDER_REPO                         the repository
# For example, once bootstrap/backend-a64 writes programs:
#     tools/arm64-ladder/run.sh -r m1.1 -- env BACKEND=backend-a64 reference/stage0/stage0.sh --unproved
# (stage0.sh makes a new WORK for each program unless WORK is set; a shared one reuses the steps of crates
# that a run has done before, as reference/stage0/README.md says.)
#
# Options:
#   -r, --rungs LIST     rung ids, milestones or "all", comma-separated (default m1.1). -l shows them.
#   -m, --match REGEX    only programs whose id matches this Perl regex
#   -n, --limit N        at most N programs (default all of them)
#   -t, --timeout S      seconds that each program may run (default 10)
#   -b, --build-timeout S  seconds that each build may take (default 7200)
#   -w, --work DIR       the work folder (default /Volumes/StorSSD/rattle/scratch/arm64-ladder/TIME)
#   -c, --catalog FILE   another catalog (default catalog.json beside this script)
#   -l, --list-rungs     print the rungs and their sizes, and stop
#   -q, --quiet          print only failures and the summary
# The exit status is 0 if every program that ran passed, 1 if any failed, and 2 for a usage error.
# Each program's folder keeps crates, build.log, program, stdout, stderr and stdout.diff; results.tsv
# in the work folder has every row. It needs only Bash 3.2 and Perl, both on macOS out of the box.

set -u
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
ladder=$here/ladder.pl
catalog=$here/catalog.json rungs=m1.1 match= limit=0 timeout=10 build_timeout=7200 work= quiet=0

usage() {
  sed -n '5,/^# in the work folder/p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
}
while [ $# -gt 0 ]; do
  case $1 in
    -r | --rungs) rungs=$2; shift 2 ;;
    -m | --match) match=$2; shift 2 ;;
    -n | --limit) limit=$2; shift 2 ;;
    -t | --timeout) timeout=$2; shift 2 ;;
    -b | --build-timeout) build_timeout=$2; shift 2 ;;
    -w | --work) work=$2; shift 2 ;;
    -c | --catalog) catalog=$2; shift 2 ;;
    -l | --list-rungs) perl "$ladder" rungs "$catalog"; exit 0 ;;
    -q | --quiet) quiet=1; shift ;;
    -h | --help) usage ;;
    --) shift; break ;;
    *) echo "run.sh: unknown option $1" >&2; usage ;;
  esac
done
[ $# -gt 0 ] || { echo "run.sh: give the compiler command after --" >&2; usage; }
compiler=("$@")
[ -n "$work" ] || work=/Volumes/StorSSD/rattle/scratch/arm64-ladder/$(date +%Y%m%d-%H%M%S)
mkdir -p "$work" && work=$(cd "$work" && pwd) || exit 2
case $catalog in /*) ;; *) catalog=$(pwd)/$catalog ;; esac

list=$work/selected.tsv
perl "$ladder" prepare "$catalog" "$repo" "$work" "$rungs" "$match" "$limit" > "$list" || exit 2
total=$(grep -c . "$list")
[ "$total" -gt 0 ] || { echo "run.sh: no program in rungs $rungs matches '$match'" >&2; exit 2; }

results=$work/results.tsv
printf 'order\trung\tverdict\tbuild_s\tstatus\twanted\tstdout\trun_s\tid\tdetail\n' > "$results"
row() { # VERDICT ORDER RUNG BUILD STATUS WANTED STDOUT RUN ID DETAIL
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$2" "$3" "$1" "$4" "$5" "$6" "$7" "$8" "$9" "${10}" >> "$results"
  if [ "$quiet" = 0 ] || [ "$1" != PASS ]; then
    printf '%5s %-5s %-13s %7s %7s %6s %-7s %6s  %s' "$2" "$3" "$1" "$4" "$5" "$6" "$7" "$8" "$9"
    [ "${10}" = - ] && echo || echo "  [${10}]"
  fi
}

echo "rungs $rungs: $total programs; compiler: ${compiler[*]}; work: $work"
printf '%5s %-5s %-13s %7s %7s %6s %-7s %6s  %s\n' order rung verdict build_s status wanted stdout run_s id
passed=0 failed=0 timed_out=0 build_failed=0 build_timed_out=0 skipped=0
seconds() { perl -MTime::HiRes=time -e 'printf "%.1f", time'; }

while IFS=$'\t' read -r folder order rung runnable id root crate proved needs; do
  if [ "$runnable" != 1 ]; then
    row SKIP "$order" "$rung" - - - - - "$id" "$(perl -MJSON::PP -0777 -ne 'print decode_json($_)->{why_not_runnable} // "not runnable"' "$folder/program.json")"
    skipped=$((skipped + 1))
    continue
  fi
  [ "$needs" != - ] || needs=
  binary=$folder/program
  rm -f "$binary"
  begin=$(seconds)
  LADDER_ID=$id LADDER_ORDER=$order LADDER_RUNG=$rung LADDER_DIR=$folder LADDER_ROOT=$root LADDER_CRATE=$crate \
    LADDER_PROVED=$proved LADDER_NEEDS=$needs LADDER_REPO=$repo \
    perl "$ladder" exec "$build_timeout" "$folder/build.log" -- "${compiler[@]}" "$folder/crates" "$binary"
  status=$?
  took=$(perl -e "printf '%.1f', $(seconds) - $begin")
  # ladder.pl says so in the log's last line, for the compiler can exit 124 itself.
  if [ "$status" = 124 ] && tail -n 1 "$folder/build.log" | grep -qx "ladder.pl: timed out after $build_timeout s"; then
    row BUILD-TIMEOUT "$order" "$rung" "$took" - - - - "$id" "no build in ${build_timeout}s; $folder/build.log"
    build_timed_out=$((build_timed_out + 1))
    continue
  elif [ "$status" != 0 ]; then
    # The last error line, if any, says more than the compiler's last line.
    last=$(grep '^error: ' "$folder/build.log" | tail -n 1 | cut -c 1-160)
    [ -n "$last" ] || last=$(grep . "$folder/build.log" | tail -n 1 | cut -c 1-100)
    row BUILD-FAIL "$order" "$rung" "$took" - - - - "$id" "exit $status: ${last:-no output}"
    build_failed=$((build_failed + 1))
    continue
  elif [ ! -x "$binary" ] || [ -d "$binary" ]; then
    row BUILD-FAIL "$order" "$rung" "$took" - - - - "$id" "the compiler exited 0 but wrote no executable"
    build_failed=$((build_failed + 1))
    continue
  fi
  IFS=$'\t' read -r verdict ran wanted same run_took detail < <(perl "$ladder" run "$folder" "$binary" "$timeout" "$repo")
  case ${verdict:-} in
    PASS) passed=$((passed + 1)) ;;
    TIMEOUT) timed_out=$((timed_out + 1)) ;;
    *) failed=$((failed + 1)); verdict=FAIL ;;
  esac
  row "$verdict" "$order" "$rung" "$took" "${ran:--}" "${wanted:--}" "${same:--}" "${run_took:--}" "$id" "${detail:-ladder.pl run gave nothing}"
done < "$list"

ran=$((passed + failed + timed_out + build_failed + build_timed_out))
echo "summary: rungs $rungs: $passed of $ran passed; $failed failed, $timed_out timed out, $build_failed build failures," \
  "$build_timed_out build timeouts, $skipped skipped (of $total; results in $results)"
[ $((failed + timed_out + build_failed + build_timed_out)) = 0 ]
