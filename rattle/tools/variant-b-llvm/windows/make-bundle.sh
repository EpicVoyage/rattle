#!/bin/bash
# make-bundle.sh CROSS_DIR [TARGET]: packs the study's six programs as COFF objects for the Windows
# workflow: windows/bundle-TARGET.tar.gz with progs/NAME.o (LLVM, -target x86_64-pc-windows-msvc,
# made on the Mac by build.sh) and progs/NAME.sys.c. The workflow compiles rt/ there and links.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cross=$1 target=${2:-windows-x86_64}
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/progs"
for p in exit42 arith loop panic vec hello; do
  cp "$cross/$p.$target.o" "$tmp/progs/$p.o"
  cp "$cross/$p.$target.sys.c" "$tmp/progs/$p.sys.c"
done
(cd "$tmp" && COPYFILE_DISABLE=1 tar czf "$here/bundle-$target.tar.gz" progs)
ls -la "$here/bundle-$target.tar.gz"
