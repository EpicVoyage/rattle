#!/bin/bash
# measure-shim.sh TREE: the darwin shim's size and entry points in TREE.
D=$1/rattle/compiler/backend/runtime/darwin
o=$(mktemp -d)
clang -arch arm64 -Wall -Werror -O2 -c "$D/shim.c" -o "$o/shim.o"
echo "shim.c lines: $(wc -l < "$D/shim.c"), shim.h lines: $(wc -l < "$D/shim.h")"
echo "handlers (HANDLER(...) bodies): $(grep -c '^HANDLER(' "$D/shim.c")"
echo "numbers with a handler (ENTRY(...)): $(grep -o "ENTRY([a-z0-9_]*)" "$D/shim.c" | grep -vc "ENTRY(name)")"
echo "exported symbols: $(nm -gU "$o/shim.o" | awk '{print $3}' | tr '\n' ' ')"
echo "__text bytes: $(size -m "$o/shim.o" | awk -F": " "/__TEXT, __text/{print \$2}"), object bytes: $(stat -f %z "$o/shim.o")"
rm -rf "$o"
