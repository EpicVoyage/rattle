#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# selftest.sh [WORK]: proves run.sh's reporting, timeouts and comparisons without any Rattle compiler.
# It builds the stand-ins in fakes.c with cc, runs run.sh on selftest/catalog.json with fake-compiler.sh,
# and checks that each program gets the verdict that the catalog says, and that the summary counts them.
# Then it runs two programs of the real catalog the same way: hello's copy passes tests/programs/hello,
# and fails tests/first_programs/bank on its stdout.
set -u
here=$(cd "$(dirname "$0")" && pwd)
work=${1:-/Volumes/StorSSD/rattle/scratch/side-ladder/selftest-$(date +%Y%m%d-%H%M%S)}
mkdir -p "$work/bin" && work=$(cd "$work" && pwd) || exit 2
problems=0

for mode in HELLO EXIT42 SPIN TRAP ECHO WAITER REFERENCE; do
  name=$(echo "$mode" | tr '[:upper:]' '[:lower:]')
  cc -O1 -D"$mode" -o "$work/bin/$name" "$here/fakes.c" || exit 1
done

# Each program's crate name, and which stand-in it gets.
pick=$(perl -MJSON::PP -0777 -ne 'print join " ", map { "$_->{app}{name}=$_->{selftest}{pick}" } @{ decode_json($_)->{programs} }' "$here/catalog.json")

echo "== run.sh on the self-test catalog"
FAKE_PICK=$pick "$here/../run.sh" -c "$here/catalog.json" -r all -t 2 -b 3 -w "$work/catalog" \
  -- "$here/fake-compiler.sh" "$work/bin" | tee "$work/catalog.out"
status=${PIPESTATUS[0]}
[ "$status" = 1 ] || { echo "selftest: run.sh exited $status, not 1, though programs fail"; problems=$((problems + 1)); }

# Each row's verdict against the one the catalog wants.
perl -MJSON::PP -0777 -ne 'print map { "$_->{id}\t$_->{selftest}{verdict}\n" } @{ decode_json($_)->{programs} }' \
  "$here/catalog.json" > "$work/wanted.tsv"
while IFS=$'\t' read -r id wanted; do
  got=$(awk -F'\t' -v id="$id" '$9 == id { print $3 }' "$work/catalog/results.tsv")
  if [ "$got" = "$wanted" ]; then
    echo "ok   $id: $got"
  else
    echo "BAD  $id: run.sh said ${got:-nothing}, wanted $wanted"
    problems=$((problems + 1))
  fi
done < "$work/wanted.tsv"
summary="summary: rungs all: 6 of 15 passed; 4 failed, 1 timed out, 3 build failures, 1 build timeouts, 1 skipped (of 16;"
grep -qF "$summary" "$work/catalog.out" || { echo "BAD  summary line; wanted: $summary"; problems=$((problems + 1)); }
grep -q $'\tBUILD-FAIL\t.*\tselftest:exits_124\texit 124: xargs: ' "$work/catalog/results.tsv" ||
  { echo "BAD  a compiler's own exit 124 wasn't a build failure with its last line"; problems=$((problems + 1)); }
grep -q $'\tBUILD-TIMEOUT\t.*\tselftest:build_hangs\t' "$work/catalog/results.tsv" &&
  tail -n 1 "$(ls -d "$work"/catalog/*build_hangs)/build.log" | grep -qx 'ladder.pl: timed out after 3 s' ||
  { echo "BAD  the hanging build's log doesn't end with ladder.pl's timeout line"; problems=$((problems + 1)); }
grep -q 'first difference at byte 0' "$work/catalog/results.tsv" || { echo "BAD  no byte offset for wrong_output"; problems=$((problems + 1)); }
[ -s "$(ls -d "$work"/catalog/*wrong_output)/stdout.diff" ] || { echo "BAD  no stdout.diff for wrong_output"; problems=$((problems + 1)); }

echo "== run.sh on the real catalog, with hello for every program"
"$here/../run.sh" -r m2.2 -m '^(tests/programs/hello:hello|tests/first_programs/bank:bank)$' -t 5 -w "$work/real" \
  -- "$here/fake-compiler.sh" "$work/bin" | tee "$work/real.out"
grep -q $'\tPASS\t.*\ttests/programs/hello:hello\t' "$work/real/results.tsv" || { echo "BAD  hello didn't pass"; problems=$((problems + 1)); }
grep -q $'\tFAIL\t.*\ttests/first_programs/bank:bank\t' "$work/real/results.tsv" || { echo "BAD  bank didn't fail"; problems=$((problems + 1)); }
# stage0's CRATES list for hello: core first, hello last, roots absolute.
head -n 1 "$(ls -d "$work"/real/*hello_hello)/crates" | grep -q '^core /.*/library/core/src/lib.rt$' &&
  tail -n 1 "$(ls -d "$work"/real/*hello_hello)/crates" | grep -q '^hello /.*/tests/programs/hello/src/main.rt core std$' ||
  { echo "BAD  hello's CRATES list"; problems=$((problems + 1)); }

echo "== a .rs program, staged for stage0 as .rt"
"$here/../run.sh" -r all -m '^tests/library/trees:long_array$' -t 5 -w "$work/staged" \
  -- "$here/fake-compiler.sh" "$work/bin" > "$work/staged.out"
staged=$(ls -d "$work"/staged/*long_array)
head -n 1 "$staged/staged/long_array.rt" | grep -qxF '#![dialect(Rust)]' &&
  tail -n 1 "$staged/crates" | grep -q "^long_array $staged/staged/long_array.rt core std\$" &&
  echo "ok   long_array.rs staged as $staged/staged/long_array.rt" ||
  { echo "BAD  long_array.rs wasn't staged"; problems=$((problems + 1)); }

echo "== every program of the real catalog prepared (CRATES lists and staging), none run"
perl "$here/../ladder.pl" prepare "$here/../catalog.json" "$(cd "$here/../../.." && pwd)" "$work/all" all '' 0 > "$work/all.tsv" ||
  { echo "BAD  ladder.pl prepare failed on the real catalog"; problems=$((problems + 1)); }
echo "prepared $(grep -c . "$work/all.tsv") folders; $(cat "$work"/all/*/crates | awk '{ print $2 }' | sort -u |
  while read -r root; do [ -f "$root" ] || echo "$root"; done | tee "$work/missing-roots" | grep -c .) roots missing"
[ ! -s "$work/missing-roots" ] || { echo "BAD  roots missing: $(head -n 3 "$work/missing-roots")"; problems=$((problems + 1)); }

if [ "$problems" = 0 ]; then echo "selftest: all checks passed ($work)"; else echo "selftest: $problems problems ($work)"; fi
[ "$problems" = 0 ]
