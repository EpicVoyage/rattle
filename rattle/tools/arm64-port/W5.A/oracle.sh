#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# oracle.sh [OUT]: the expected outputs, from real tools on this Mac. Each std program of catalog.json is
# built by rustc -O (its #![dialect(Rust)] line taken out) and run as the ladder runs it; its stdout is
# PROGRAM/expected.stdout. core/shifts_ok gets a rustc -O twin (main renamed, its u8 made the exit status),
# whose status goes to core/shifts_ok/expected.status, and core/sys_calls a C twin built by clang -O2, whose
# stdout and status go to core/sys_calls/expected.stdout and expected.status. With CHECK=1 nothing is written:
# the outputs are compared with the files there instead.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-/Volumes/StorSSD/rattle/scratch/w5-W5.A/oracle}
mkdir -p "$out"
fail=0
keep() { # FILE TEXT-FILE
  if [ "${CHECK:-0}" = 1 ]; then
    cmp -s "$1" "$2" && echo "same: $1" || { echo "DIFFERS: $1"; diff "$1" "$2" | head; fail=1; }
  else cp "$2" "$1"; fi
}
for name in sleep hashmap_new dirs; do
  grep -v '^#!\[dialect(Rust)\]$' "$here/$name/main.rt" > "$out/$name.rs"
  nice -n 10 rustc -O --edition 2021 -o "$out/$name" "$out/$name.rs" 2> "$out/$name.rustc" || { cat "$out/$name.rustc"; fail=1; continue; }
  args=()
  if [ "$name" = dirs ]; then rm -rf "$out/dirs.scratch"; mkdir -p "$out/dirs.scratch"; args=("$out/dirs.scratch"); fi
  (cd "$out" && "./$name" ${args[@]+"${args[@]}"} > "$name.stdout" 2> "$name.stderr"); status=$?
  echo "$name: rustc -O build status 0, run status $status"
  [ $status = 0 ] || fail=1
  keep "$here/$name/expected.stdout" "$out/$name.stdout"
done

# core/shifts_ok: the same functions under rustc -O; its main gives the status.
sed -e '/^#!\[dialect(Rust)\]$/d' -e 's/^fn main() -> u8 {/fn checksum() -> u8 {/' "$here/core/shifts_ok/main.rt" > "$out/shifts_ok.rs"
printf '\nfn main() {\n    std::process::exit(checksum() as i32)\n}\n' >> "$out/shifts_ok.rs"
nice -n 10 rustc -O --edition 2021 -o "$out/shifts_ok" "$out/shifts_ok.rs" 2> "$out/shifts_ok.rustc" || { cat "$out/shifts_ok.rustc"; fail=1; }
"$out/shifts_ok"; echo $? > "$out/shifts_ok.status"
echo "shifts_ok: rustc -O twin status $(cat "$out/shifts_ok.status")"
keep "$here/core/shifts_ok/expected.status" "$out/shifts_ok.status"

# core/sys_calls: the C twin makes the same calls through libSystem, with Linux's numbers for the errors.
nice -n 10 clang -O2 -Wall -o "$out/sys_calls_c" "$here/core/sys_calls/twin.c" || fail=1
rm -rf "$out/sys_calls.run" && mkdir -p "$out/sys_calls.run"
(cd "$out/sys_calls.run" && "$out/sys_calls_c" > ../sys_calls.stdout); echo $? > "$out/sys_calls.status"
echo "sys_calls: C twin status $(cat "$out/sys_calls.status")"
keep "$here/core/sys_calls/expected.stdout" "$out/sys_calls.stdout"
keep "$here/core/sys_calls/expected.status" "$out/sys_calls.status"
exit $fail
