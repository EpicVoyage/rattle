#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
compiler=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")/../../.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
build() {
  "$compiler" build --unproved --threads 2 "$@" --crate-name app --output "$tmp/app.o" \
    --library-crates core core="$PWD/library/core/src/lib.rt" \
    app="$PWD/tools/arm64-port/M5-quick/constant.rt,core" </dev/null
}
for order in 1 2; do
  flags=(-O3 --target aarch64-macos)
  if [ "$order" = 2 ]; then flags=(--target aarch64-macos -O3); fi
  if build "${flags[@]}" 2>"$tmp/error"; then
    echo "unexpected native -O3 success, review target support" >&2
    exit 1
  fi
  test ! -e "$tmp/app.o"
  grep -F 'native -O3 is unavailable for aarch64-macos' "$tmp/error"
done
build --target aarch64-macos --baseline
file "$tmp/app.o" | grep 'Mach-O.*arm64'
