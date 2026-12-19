#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# link.sh FLAT OUT [X]: makes the arm64 macOS executable OUT from a backend-a64 image.
#
# FLAT is the image as assemble.sh writes it, [0, bss): the header page (src/Linker/Header.antt,
# container/image.h), the pointers, rodata, text and data. This is variant (b) of
# tools/arm64-port/P1.1/NOTE.md, ld-wrapped: FLAT is split into text.bin = [0, data) and
# data.bin = [data, bss), and ld puts them with -sectcreate into the segments __RATTLE_TEXT (r-x)
# and __RATTLE_DATA (rw), pinned with -segaddr at X and X + data, so that the text-to-data distance
# is the layout's. zero.o adds the zero-fill [bss, end) to __RATTLE_DATA. The C entry stub and the
# Linux-over-libSystem shim are linked in, and ld signs OUT ad hoc. X is the image base, 0x110000000
# unless given; it must keep the image below the arm64 shared region at 0x180000000.
#
# START_C= names the entry stub (default: container/start.c if it exists, else runtime/start.c).
# The intermediate files go in LINK_DIR (default: FLAT's folder/link); KEEP_LINK_DIR=1 keeps them.

set -euo pipefail
if [ $# -lt 2 ] || [ $# -gt 3 ]; then echo "usage: link.sh FLAT OUT [X]" >&2; exit 2; fi
container=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
backend=$(dirname "$container") root=$(cd "$container/../../.." && pwd)
flat=$1 out=$2 X=$((${3:-0x110000000}))
shared_region=$((0x180000000)) page=16384
fail() { echo "error: link.sh: $*" >&2; exit 1; }
hex() { printf '0x%x' "$1"; }

[ -f "$flat" ] || fail "no image $flat"
if [ -n "${START_C:-}" ]; then start_c=$START_C
elif [ -f "$container/start.c" ]; then start_c=$container/start.c
else start_c=$backend/runtime/start.c; fi
shim_c=$root/compiler/backend/runtime/darwin/shim.c
[ -f "$start_c" ] && [ -f "$shim_c" ] || fail "missing $start_c or $shim_c"

# The layout record, as image.h describes it.
[ "$(head -c 8 "$flat")" = RATTLEA6 ] || fail "$flat has no RATTLEA6 header"
record=($(od -An -v -t u8 -j 8 -N 48 "$flat"))
[ ${#record[@]} = 6 ] || fail "$flat is too short for its header"
entry=${record[0]} data=${record[1]} bss=${record[2]} end=${record[3]}
pointers=${record[4]} pointers_end=${record[5]}
size=$(wc -c < "$flat" | tr -d ' ')
((data % page == 0 && bss % page == 0 && end % page == 0)) || fail "sections are not 16 KiB aligned"
((pointers == page && pointers <= pointers_end && pointers_end <= data)) || fail "bad pointer list bounds"
((entry < data && data < bss && bss < end)) || fail "bad layout: entry $entry data $data bss $bss end $end"
((size == bss)) || fail "$flat has $size bytes; its header says bss = $bss"
((X % page == 0)) || fail "the image base $(hex $X) is not 16 KiB aligned"
((X + end <= shared_region)) ||
  fail "the image [$(hex $X), $(hex $((X + end)))) must end below the shared region at $(hex $shared_region)"

work=${LINK_DIR:-$(dirname "$flat")/link}
rm -rf "$work" && mkdir -p "$work"
head -c "$data" "$flat" > "$work/text.bin"
tail -c +$((data + 1)) "$flat" > "$work/data.bin"

cc=(clang -arch arm64 -Wall -Werror -O2)
"${cc[@]}" -x assembler-with-cpp -DZERO_SIZE=$((end - bss)) -c "$container/zero.s" -o "$work/zero.o"
"${cc[@]}" -I "$container" -I "$(dirname "$shim_c")" -c "$start_c" -o "$work/start.o"
"${cc[@]}" -c "$shim_c" -o "$work/shim.o"
# zero.o first: ld orders the segments by first appearance (NOTE.md gotcha 1).
# The ld of Xcode 16 (ld-1167, macOS 15) makes __PAGEZERO 0 bytes when segments are pinned with
# -segaddr, -pagezero_size or not, and the kernel kills that program at launch (exit 137,
# "Malformed Mach-o"). The ld of Xcode 26 doesn't. So: link, check __PAGEZERO, and if it is wrong
# link again with -ld_classic, which Xcode 16 still has and which does it right.
link() {
  rm -f "$out"
  clang -arch arm64 "$work/zero.o" "$work/start.o" "$work/shim.o" -o "$out" "$@" \
    -Wl,-pagezero_size,0x100000000 \
    -Wl,-sectcreate,__RATTLE_TEXT,__image,"$work/text.bin" \
    -Wl,-sectcreate,__RATTLE_DATA,__image,"$work/data.bin" \
    -Wl,-segprot,__RATTLE_TEXT,rx,rx -Wl,-segprot,__RATTLE_DATA,rw,rw \
    -Wl,-segaddr,__RATTLE_TEXT,"$(hex $X)" -Wl,-segaddr,__RATTLE_DATA,"$(hex $((X + data)))" \
    -Wl,-sectalign,__RATTLE_TEXT,__image,0x4000 -Wl,-sectalign,__RATTLE_DATA,__image,0x4000
}
pagezero_ok() {
  otool -l "$out" | awk '$1 == "segname" { seg = $2 }
    seg == "__PAGEZERO" && $1 == "vmaddr" { a = $2 } seg == "__PAGEZERO" && $1 == "vmsize" { n = $2 }
    END { exit !(a == "0x0000000000000000" && n == "0x0000000100000000") }'
}
link
if ! pagezero_ok; then
  echo "link.sh: this ld ($(ld -v 2>&1 | head -1 | sed 's/.*PROJECT://')) gave a bad __PAGEZERO; linking with -ld_classic" >&2
  link -Wl,-ld_classic 2>&1 | grep -v "ld_classic is deprecated" >&2 || true
  [ -f "$out" ] && pagezero_ok || fail "no __PAGEZERO of 4 GiB at 0 in $out, even with -ld_classic"
fi

# Where ld put things: segment and section starts, and the sizes, must be the layout's.
otool -l "$out" | awk -v X="$X" -v data="$data" -v bss="$bss" -v end="$end" '
  function strtonum_(text,   i, n) {  # 0x hex or decimal; POSIX awk has no strtonum
    if (text !~ /^0x/) return text + 0
    n = 0
    for (i = 3; i <= length(text); i++) n = n * 16 + index("0123456789abcdef", tolower(substr(text, i, 1))) - 1
    return n
  }
  $1 == "segname" { seg = $2 } $1 == "sectname" { sect = $2; insect = 1 }
  $1 == "cmd" { insect = 0 }
  $1 == "vmaddr" { vmaddr[seg] = strtonum_($2) } $1 == "vmsize" { vmsize[seg] = strtonum_($2) }
  $1 == "filesize" { filesize[seg] = strtonum_($2) }
  insect && $1 == "addr" { addr[seg "," sect] = strtonum_($2) }
  insect && $1 == "size" { ssize[seg "," sect] = strtonum_($2) }
  function want(what, got, expected) {
    if (got != expected) { printf "error: link.sh: %s is 0x%x, not 0x%x\n", what, got, expected > "/dev/stderr"; bad = 1 }
  }
  END {
    want("__RATTLE_TEXT vmaddr", vmaddr["__RATTLE_TEXT"], X)
    want("__RATTLE_TEXT vmsize", vmsize["__RATTLE_TEXT"], data)
    want("__RATTLE_TEXT,__image addr", addr["__RATTLE_TEXT,__image"], X)
    want("__RATTLE_TEXT,__image size", ssize["__RATTLE_TEXT,__image"], data)
    want("text-to-data distance", vmaddr["__RATTLE_DATA"] - vmaddr["__RATTLE_TEXT"], data)
    want("__RATTLE_DATA,__image addr", addr["__RATTLE_DATA,__image"], X + data)
    want("__RATTLE_DATA,__image size", ssize["__RATTLE_DATA,__image"], bss - data)
    want("__RATTLE_DATA,__zero addr", addr["__RATTLE_DATA,__zero"], X + bss)
    want("__RATTLE_DATA filesize", filesize["__RATTLE_DATA"], bss - data)
    if (vmsize["__RATTLE_DATA"] < end - data) want("__RATTLE_DATA vmsize", vmsize["__RATTLE_DATA"], end - data)
    exit bad
  }' || fail "ld did not keep the layout; $out is unusable"
# ld signed it (adhoc, linker-signed). Nothing may patch the file after this.
codesign -v "$out" 2>&1 || fail "codesign -v refuses $out"
[ "${KEEP_LINK_DIR:-}" = 1 ] || rm -rf "$work"
