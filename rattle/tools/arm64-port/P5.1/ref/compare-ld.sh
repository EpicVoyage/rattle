#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# compare-ld.sh WRITER OUTDIR NAME OBJECT.o...: links the objects twice, with `cc -arch arm64` (ld,
# which signs) and with WRITER (`macho_exec.py`, or P5.1's `macho-exec` driver of the Rattle writer:
# any command taking OUT OBJECT...), and prints what differs in the ways that matter to dyld and the
# kernel: the load commands (otool -l, addresses aside), the fixups (dyld_info: rebases, and the set
# of bound symbols), the exports, the signature (codesign -dvvv), dyld's own view (DYLD_PRINT_SEGMENTS,
# DYLD_PRINT_BINDINGS) and the run (status, stdout). Both runs take no arguments.
set -uo pipefail
[ $# -ge 4 ] || { echo "usage: compare-ld.sh WRITER OUTDIR NAME OBJECT.o..." >&2; exit 2; }
writer=$1 out=$2 name=$3
shift 3
mkdir -p "$out/ld" "$out/rt"
export MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-13.0}
rm -f "$out/ld/$name" "$out/rt/$name"
cc -arch arm64 "$@" -o "$out/ld/$name" || exit 1
case $writer in *.py) python3 "$writer" "$out/rt/$name" "$@" ;; *) "$writer" "$out/rt/$name" "$@" ;; esac || exit 1
chmod +x "$out/rt/$name"
for k in ld rt; do
  f=$out/$k/$name
  otool -l "$f" | grep -E "^ +cmd |segname|sectname" | tr -s ' ' > "$out/$k.commands"
  dyld_info -fixups "$f" | awk 'NR > 2 { print $4 }' | sort | uniq -c > "$out/$k.fixup-kinds"
  dyld_info -fixups "$f" | awk 'NR > 2 && $4 == "bind" { print $5 }' | sort -u > "$out/$k.binds"
  dyld_info -exports "$f" | awk 'NR > 2 { print $2 }' | sort > "$out/$k.exports"
  codesign -dvvv "$f" 2>&1 | grep -E "^(Format|CodeDirectory|Hash type|Signature|Identifier)" > "$out/$k.codesign"
  codesign -v -v "$f" > "$out/$k.verify" 2>&1; echo "verify exit $?" >> "$out/$k.verify"
  DYLD_PRINT_BINDINGS=1 "$f" > "$out/$k.stdout" 2> "$out/$k.dyld"; echo "exit $?" >> "$out/$k.stdout"
  grep -o '/bind#[0-9]*> -> 0x[0-9a-f]* <[^>]*>' "$out/$k.dyld" | sed 's/.*<//; s/>$//' | sort -u > "$out/$k.dyld-binds"
done
echo "== $name: load commands (ld | Rattle)"; diff -y -W 100 --suppress-common-lines "$out/ld.commands" "$out/rt.commands"
echo "== fixups by kind (ld | Rattle)"; paste "$out/ld.fixup-kinds" "$out/rt.fixup-kinds"
echo "== bound symbols: $(wc -l < "$out/ld.binds") | $(wc -l < "$out/rt.binds"), differ: $(diff "$out/ld.binds" "$out/rt.binds" | grep -c '^[<>]')"
echo "== exports differ: $(diff "$out/ld.exports" "$out/rt.exports" | grep -c '^[<>]')"
echo "== codesign -dvvv"; paste -d '|' "$out/ld.codesign" "$out/rt.codesign"
echo "== codesign -v -v: ld $(tail -1 "$out/ld.verify"), Rattle $(tail -1 "$out/rt.verify")"
echo "== DYLD_PRINT_BINDINGS, the library/symbol that each import resolved to: ld $(wc -l < "$out/ld.dyld-binds"), Rattle $(wc -l < "$out/rt.dyld-binds"), differ: $(diff "$out/ld.dyld-binds" "$out/rt.dyld-binds" | grep -c '^[<>]')"
echo "== run: ld $(tail -1 "$out/ld.stdout"), Rattle $(tail -1 "$out/rt.stdout"); stdout $(cmp -s "$out/ld.stdout" "$out/rt.stdout" && echo same || echo DIFFERS)"
