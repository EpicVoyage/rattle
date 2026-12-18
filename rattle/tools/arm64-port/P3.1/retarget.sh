#!/opt/homebrew/bin/bash
# P3.1: make every crate root that claims only x86_64-linux claim aarch64-macos too.
#
# NOT RUN YET. Land it together with the options.rt change (edition default = both targets):
# with the new default, a crate that has no #![targets] (core, std, alloc and ~1200 test and tool
# crates) claims both, and then any such crate that depends on a root still saying only
# "x86_64-linux" fails with DependencyLacksTarget(Arm64Macos).
#
# Usage:  retarget.sh            list the files it would change (dry run, changes nothing)
#         retarget.sh --apply    rewrite them in place
#
# It matches only a whole line that is exactly  #![targets("x86_64-linux")]  so it leaves alone:
#   compiler/resolve/src/collect/options.rt          (doc example, already rewritten by P3.1)
#   compiler/proving/proof-terms/src/terms/text.rt   (the string NARROW_WORDS, a message)
#   compiler/resolve/tests/src/errors.rt             (test strings)
#   tests/language/errors/target.rt                  (#![targets()], an error test)
# Expected: 258 files (seen 2026-12-18 on branch arm64-macos), all .rt, none .rs.

set -euo pipefail
export PATH=/opt/homebrew/opt/coreutils/libexec/gnubin:/opt/homebrew/opt/findutils/libexec/gnubin:/opt/homebrew/opt/gnu-sed/libexec/gnubin:/opt/homebrew/opt/grep/libexec/gnubin:$PATH
sed --version 2>/dev/null | grep -q 'GNU sed' || { echo "needs GNU sed" >&2; exit 1; }

cd /Volumes/StorSSD/rattle/rattle

# The exact selection and the exact rewrite:
#   grep -rlx --include='*.rt' --include='*.rs' '#!\[targets("x86_64-linux")\]' . \
#     | xargs -d '\n' sed -i 's/^#!\[targets("x86_64-linux")\]$/#![targets("x86_64-linux", "aarch64-macos")]/'
mapfile -t files < <(grep -rlx --include='*.rt' --include='*.rs' '#!\[targets("x86_64-linux")\]' . \
  | sed 's|^\./||' | LC_ALL=C sort)

echo "${#files[@]} files"
if [[ "${1:-}" != "--apply" ]]; then
  printf '%s\n' "${files[@]}"
  exit 0
fi

sed -i 's/^#!\[targets("x86_64-linux")\]$/#![targets("x86_64-linux", "aarch64-macos")]/' -- "${files[@]}"

# Check: none left, and exactly as many now claim both.
left=$(grep -rlx --include='*.rt' --include='*.rs' '#!\[targets("x86_64-linux")\]' . | wc -l)
both=$(grep -rlx --include='*.rt' --include='*.rs' '#!\[targets("x86_64-linux", "aarch64-macos")\]' . | wc -l)
echo "left with only x86_64-linux: $left; claiming both: $both"
[[ "$left" -eq 0 && "$both" -eq "${#files[@]}" ]]
