#!/bin/bash
# P1.1: rebuilds both container variants and runs every check. Usage: run_tests.sh [big]
set -uo pipefail
cd "$(dirname "$0")"
fail=0
check() { if [ "$2" = "$3" ]; then echo "PASS $1 ($2)"; else echo "FAIL $1: got '$2', want '$3'"; fail=1; fi; }
[ "${1:-}" = big ] && export P11_BIG=1

echo "== (a) hand-made Mach-O"
mkdir -p a
for p in exit42 data-svc data-call-import; do
  python3 -I p11.py a $p a/$p > /dev/null
  codesign -s - -f a/$p 2> /dev/null
  codesign -v a/$p 2>&1 && echo "PASS codesign -v a/$p" || { echo "FAIL codesign -v a/$p"; fail=1; }
  out=$(./a/$p); code=$?
  check "a/$p exit" $code 42
  [ $p = exit42 ] || check "a/$p stdout" "$out" hello
done
otool -l a/data-call-import | awk '/segname|sectname/{n=$2} /vmaddr|^ *addr/{a=$2} /vmsize|^ *size/{print n, a, $2}' | sort -u

echo "== (b) ld -sectcreate into pinned segments"
for p in exit42 data-call; do
  b/link.sh $p
  source b/$p/layout.mk
  codesign -v b/$p/app 2>&1 && echo "PASS codesign -v b/$p (linker-signed)" || { echo "FAIL codesign -v b/$p"; fail=1; }
  out=$(./b/$p/app); code=$?
  check "b/$p exit" $code 42
  [ $p = exit42 ] || check "b/$p stdout" "$out" hello
  t=$(otool -l b/$p/app | grep -A3 'sectname __image' | awk '/segname/{s=$2} /addr/{print s, $2}')
  echo "$t"
  ta=$(echo "$t" | awk '$1=="__RATTLE_TEXT"{print $2}'); da=$(echo "$t" | awk '$1=="__RATTLE_DATA"{print $2}')
  check "b/$p otool distance data-text" $(printf '0x%x' $((da - ta))) $(printf '0x%x' $((DATA)))
  codesign -s - -f b/$p/app 2> /dev/null && codesign -v b/$p/app && ./b/$p/app > /dev/null
  check "b/$p after codesign -s - -f" $? 42
done

echo "== (b-std) the same blobs in the standard __TEXT/__DATA: distance not pinned (expect 99)"
for big in 0 100000; do
  clang -arch arm64 -O1 -Ib/exit42 -DBIG=$big b/std/stub.c -o b/std/app-$big \
    -Wl,-sectcreate,__TEXT,__rattle,b/exit42/text.bin -Wl,-sectcreate,__DATA,__rattle,b/exit42/data.bin \
    -Wl,-sectalign,__TEXT,__rattle,0x4000 -Wl,-sectalign,__DATA,__rattle,0x4000 2>/dev/null ||
    clang -arch arm64 -O1 -Ib/exit42 b/std/stub.c -o b/std/app-$big \
    -Wl,-sectcreate,__TEXT,__rattle,b/exit42/text.bin -Wl,-sectcreate,__DATA,__rattle,b/exit42/data.bin \
    -Wl,-sectalign,__TEXT,__rattle,0x4000 -Wl,-sectalign,__DATA,__rattle,0x4000
  ./b/std/app-$big; code=$?
  d=$(otool -l b/std/app-$big | grep -A3 'sectname __rattle' | awk '/addr/{print $2}' | paste -sd' ' -)
  echo "INFO b-std stub-data=$big exit=$code __rattle addrs: $d (layout wants distance 0x10000)"
done
exit $fail
