#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# test.sh EXE: builds a small tree, runs linecount on it, and checks its stdout, its report and its errors.
set -euo pipefail
exe=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
work=$(mktemp -d "${TMPDIR:-/tmp}/linecount.XXXXXX"); trap 'rm -rf "$work"' EXIT
cd "$work"
mkdir -p tree/src/deep/deeper tree/docs
printf 'a\nb\nc\n' > tree/src/one.rs
seq 1 120 > tree/src/deep/two.rs
printf 'no newline at the end' > tree/src/deep/deeper/three.rs
seq 1 7 > tree/docs/notes.md
: > tree/empty.rs
ln -s ../src/one.rs tree/docs/link.rs
fail=0
check() { if [ "$1" = "$2" ]; then echo "ok: $3"; else echo "FAIL: $3"; echo "  got:  $(printf '%q' "$1")"; echo "  want: $(printf '%q' "$2")"; fail=1; fi; }

got=$("$exe" tree --ext rs --out rs.txt --top 2)
check "$got" "4 files, 124 lines, 1 skipped, 0 unreadable
     120 src/deep/two.rs
       3 src/one.rs
report: rs.txt" "stdout with --ext rs"
check "$(cat rs.txt)" "     120 src/deep/two.rs
       3 src/one.rs
       1 src/deep/deeper/three.rs
       0 empty.rs
     124 total" "report with --ext rs"

got=$("$exe" tree --top 0)
check "$got" "5 files, 131 lines, 1 skipped, 0 unreadable
report: report.txt" "all files, default report"
check "$(tail -n 1 report.txt)" "     131 total" "default report's total"

set +e
"$exe" 2> err.txt; st=$?
check "$st $(head -n 1 err.txt)" "2 linecount: no DIR" "usage error"
"$exe" missing-dir 2> err.txt; st=$?
check "$st $(cat err.txt)" "1 linecount: missing-dir: No such file or directory (os error 2)" "missing directory"
set -e
exit $fail
