#!/bin/bash
# link.sh PROGRAM [X]: links b/PROGRAM/app from text.bin, data.bin and the stub; X = image base (vmaddr)
set -euo pipefail
cd "$(dirname "$0")"
p=$1 X=${2:-0x110000000}
mkdir -p $p && python3 -I ../p11.py b $p $p >/dev/null
source $p/layout.mk
D=$(printf '0x%x' $((X + DATA)))
extra=; [ $p = data-call ] && extra=-DGIVE_WRITE
clang -arch arm64 -O1 $extra -c stub.c -o $p/stub.o
clang -arch arm64 -DZERO_SIZE=$((END - BSS)) -c zero.s -o $p/zero.o
clang -arch arm64 $p/zero.o $p/stub.o -o $p/app \
  -Wl,-sectcreate,__RATTLE_TEXT,__image,$p/text.bin -Wl,-sectcreate,__RATTLE_DATA,__image,$p/data.bin \
  -Wl,-segprot,__RATTLE_TEXT,rx,rx -Wl,-segprot,__RATTLE_DATA,rw,rw \
  -Wl,-segaddr,__RATTLE_TEXT,$X -Wl,-segaddr,__RATTLE_DATA,$D \
  -Wl,-sectalign,__RATTLE_TEXT,__image,0x4000 -Wl,-sectalign,__RATTLE_DATA,__image,0x4000
