#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# gen-crates.sh RATTLE [TOP] > FILE.crates: TOP's crate graph (default compiler/cli/rattle) as a .crates file
# (name root deps...), read with bootstrap/steps.sh's own name/root/dependencies/crates functions, as
# compile_with_antt writes stage 1's list, but for stage 2 (compile_with_prover): without UNPROVED, so
# `# specs only` dependencies stay. RATTLE_TARGET defaults to aarch64-macos here, so `assembler` is the A64
# one (compiler/backend/arm64/assembler, with its own BUILD deps, arm64_encode among them).
set -euo pipefail
cd "$1"
export RATTLE_TARGET=${RATTLE_TARGET:-aarch64-macos}
eval "$(sed -n '/^assembler() {/,/^}/p; /^name() {/,/^}/p; /^root() {/,/^}/p; /^dependencies() {/,/^}/p; /^crates() (/,/^)/p' bootstrap/steps.sh)"
for crate in $(crates "${2:-compiler/cli/rattle}"); do
  echo "$(name "$crate") $PWD/$(root "$crate")" $(for dependency in $(dependencies "$crate"); do name "$dependency"; done)
done
