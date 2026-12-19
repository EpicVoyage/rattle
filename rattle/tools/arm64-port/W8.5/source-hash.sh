#!/usr/bin/env bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# source-hash.sh RATTLE [--check]: rewrites only RATTLE/build/compiler/cli/source-hash/src/lib.rt (the
# compiler_source crate) as bootstrap/steps.sh's generate_sources does, with RATTLE_TARGET=aarch64-macos.
# W8.5 changes no AnTT file, so table_listings and logic_hashes stay as W8.4's generate.sh wrote them.
# With --check it only prints the hash it would write, beside the one that is there.
set -euo pipefail
cd "$1"
export LC_ALL=C RATTLE_TARGET=${RATTLE_TARGET:-aarch64-macos}
eval "$(sed -n '/^assembler() {/,/^}/p; /^name() {/,/^}/p; /^root() {/,/^}/p; /^dependencies() {/,/^}/p; /^crates() (/,/^)/p;
  /^hash_compiler() {/,/^}/p' bootstrap/steps.sh)"
out=build/compiler/cli/source-hash/src/lib.rt
new=$(hash_compiler | compiler/cli/source-hash/quote.sh)
if [ "${2:-}" = --check ]; then
  echo "now:   $(grep -o '"[0-9a-f]*"' $out)"
  echo "would: $(echo "$new" | grep -o '"[0-9a-f]*"')"
else
  hash_compiler | compiler/cli/source-hash/quote.sh > $out.tmp && mv $out.tmp $out
  cat $out; echo
fi
