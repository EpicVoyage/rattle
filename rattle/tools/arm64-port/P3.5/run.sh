#!/bin/bash
# Rebuilds every oracle and runs the C test of ref.c.
set -e
cd "$(dirname "$0")"
python3 -I gen_linked.py
clang -arch arm64 -c linked.s -o linked.o
./link.sh 2>&1 | grep -v "segment_order of __TEXT is ignored" || true
python3 -I extract.py linked linked.manifest linked.vectors
python3 -I gen_sweep.py
clang -O1 -Wall -Wextra -Wno-unused-function -Wno-unused-result -arch arm64 test.c -o test
./test linked.vectors sweep.vectors
