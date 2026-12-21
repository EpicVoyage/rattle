#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")"
export ANTT=${ANTT:-../../../build/cargo-mac/release/antt}
nice -n 10 "$ANTT" check -j 1 --no-cache src
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mac=../../rattle-mac/library
clang -arch arm64 -std=c11 -Wall -Werror -I"$mac" "$mac/start.c" model-host.c -o "$work/host"
for scenario in 0 1 2; do
    perl -e 'alarm 10; exec @ARGV or die $!' "$work/host" "$scenario"
done
clang -arch arm64 -std=c11 -Wall -Werror -I"$mac" -DNO_THREAD -Dpthread_create=fail_create \
    "$mac/start.c" ../../../tests/rattle-mac/library/failure.c -o "$work/no-thread"
perl -e 'alarm 10; exec @ARGV or die $!' "$work/no-thread"
echo "C adapter passed park, premature returns (0 and 17) and creation failure"
