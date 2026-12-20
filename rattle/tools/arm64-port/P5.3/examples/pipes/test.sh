#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# test.sh EXE: runs pipes and compares its output with the expected lines.
set -uo pipefail
exe=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
got=$(cd "$(dirname "$exe")" && "$exe" 2>&1); st=$?
want='pipes: started child true
pipes: sent "alpha", got "5 ALPHA"
pipes: sent "beta", got "4 BETA"
pipes: sent "gamma delta", got "11 GAMMA DELTA"
pipes: after closing its input: "done 3"
pipes: child said on stderr "child: 3 lines"; exit code Some(3), success false
pipes: sort gave 20000 lines, first 19999, last 0, status Some(0)
pipes: sh said "hello in /", stderr "oops", code Some(5)
pipes: missing program: NotFound
pipes: sleeper still running: true
pipes: killed sleeper: code None, signal Some(9)
pipes: true: true'
if [ "$st" = 0 ] && [ "$got" = "$want" ]; then echo "ok: pipes (12 lines, exit 0)"; exit 0; fi
echo "FAIL: pipes exit $st"; diff <(echo "$want") <(echo "$got"); exit 1
