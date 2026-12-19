#!/bin/bash
# 4B.4: runs bootstrap/notices.sh natively on macOS, in an APFS clone, so build/notices of the real tree is
# untouched. real.sh SCRATCH [NOTICES_SH]: clones rattle (without build/ and .git), ../antt and ../x86-model
# into SCRATCH/nt, puts NOTICES_SH (default: the tree's) in, and runs it with /bin/bash (3.2) through its
# shebang. It needs a network for `cargo fetch`.
#
# TEST ONLY: copy_crate resolves `=VERSION` afresh, which fails for a version that crates.io has yanked
# (serde_core 1.0.229 on 2026-12-19, on any host). With YANK_FALLBACK=1 (the default) the copy falls back to
# Cargo's unpacked folder for such a crate; the tree's script is not changed.
set -euo pipefail
scratch=$1
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../../.." && pwd)
script=${2:-$repo/bootstrap/notices.sh}
nt=$scratch/nt
if [ ! -d "$nt/rattle" ]; then
  mkdir -p "$nt/rattle"
  for e in $(cd "$repo" && ls -A | grep -vx 'build\|.git'); do nice -n 10 cp -cR "$repo/$e" "$nt/rattle/"; done
  nice -n 10 cp -cR "$repo/../antt" "$nt/antt"
  nice -n 10 cp -cR "$repo/../x86-model" "$nt/x86-model"
fi
cp "$script" "$nt/rattle/bootstrap/notices.sh"
cp "$repo/bootstrap/notices.md" "$repo/bootstrap/mac-env.sh" "$nt/rattle/bootstrap/"
if [ "${YANK_FALLBACK:-1}" = 1 ]; then
  python3 -I - "$nt/rattle/bootstrap/notices.sh" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''--manifest-path "$scratch" |
    grep -o "[^\\"]*/$1-$2/Cargo.toml")'''
new = '''--manifest-path "$scratch" 2> /dev/null |
    grep -o "[^\\"]*/$1-$2/Cargo.toml") || manifest=$(ls "${CARGO_HOME:-$HOME/.cargo}"/registry/src/*/"$1-$2"/Cargo.toml | head -1)'''
assert s.count(old) == 1, 'copy_crate changed; update real.sh'
open(p, 'w').write(s.replace(old, new))
PY
fi
cd "$nt"
nice -n 10 ./rattle/bootstrap/notices.sh
readme=$nt/rattle/build/notices/README.md
! grep -qiE 'musl|unwind' "$readme" && grep -q "apart from macOS's libSystem" "$readme" || { echo "FAIL: README"; exit 1; }
echo "ok: $(grep -c '^| ' "$readme") table rows; $(ls "$nt/rattle/build/notices/crates" | wc -l) crates; $(sed -n 's/.*standard library of \(.*\) | .toolchain.*/\1/p' "$readme")"
