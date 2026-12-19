#!/bin/bash
# 4B.4: bootstrap/notices.sh with stub cargo, rustc and uname, so that the Linux path can be checked on the Mac.
#
# fake.sh OUT OS NOTICES_SH...: for each NOTICES_SH (a copy of bootstrap/notices.sh), builds a small fake
# tree in OUT/<i>/ (rattle/, antt/, x86-model/, a sysroot and a registry), runs it with `uname -s` = OS and
# writes OUT/<i>/log (every cargo and rustc call) and OUT/<i>/rattle/build/notices. Then:
#   - OS=Linux: the logs and the notices of all NOTICES_SH must be identical (diff -r), and say musl;
#   - OS=Darwin: the first one's notices must have no musl row, and its calls must name aarch64-apple-darwin.
# Needs GNU tools and Bash >= 4.4 (it puts Homebrew's gnubin first). Writes nothing outside OUT.
set -euo pipefail
out=$1 os=$2
shift 2
brew=${HOMEBREW_PREFIX:-/opt/homebrew}
gnu=$brew/opt/coreutils/libexec/gnubin:$brew/opt/findutils/libexec/gnubin:$brew/opt/gnu-sed/libexec/gnubin:$brew/opt/grep/libexec/gnubin:$brew/opt/gawk/libexec/gnubin:$brew/bin
export PATH=$gnu:$PATH
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../../.." && pwd)
rm -rf "$out"
mkdir -p "$out"
i=0
for script in "$@"; do
  i=$((i + 1))
  d=$out/$i
  mkdir -p "$d"/{stubs,rattle/bootstrap/image,antt/third_party/x,x86-model,sysroot/share/doc/rust/licenses,reg}
  cp "$script" "$d/rattle/bootstrap/notices.sh"
  cp "$repo/bootstrap/notices.md" "$repo/bootstrap/mac-env.sh" "$d/rattle/bootstrap/"
  cp "$repo/bootstrap/image/Cargo.toml" "$d/rattle/bootstrap/image/"
  echo rattle-license > "$d/rattle/LICENSE"
  echo musl-license > "$d/rattle/bootstrap/LICENSE-MUSL"
  echo antt > "$d/antt/LICENSE"; echo antt > "$d/antt/NOTICE.md"; echo x > "$d/antt/third_party/x/LICENSE"
  echo model > "$d/x86-model/LICENSE"
  for f in COPYRIGHT-library.html licenses/{Apache-2.0,BSD-2-Clause,LLVM-exception,MIT,NCSA,Unicode-3.0}.txt; do
    echo "$f" > "$d/sysroot/share/doc/rust/$f"
  done
  for t in x86_64-unknown-linux-musl aarch64-apple-darwin; do
    mkdir -p "$d/sysroot/lib/rustlib/$t/lib"
    printf 'x/rust/deps/hashbrown-0.15.5/src\0y/rust/deps/getopts-0.2.21/z' > "$d/sysroot/lib/rustlib/$t/lib/libstd-$t.rlib"
    printf 'q/rust/deps/libc-0.2.170/r' > "$d/sysroot/lib/rustlib/$t/lib/liblibc-$t.rmeta"
  done
  for c in foo-1.0.0 bar-2.1.0 hashbrown-0.15.5 libc-0.2.170 compiler_builtins-0.1.160; do
    mkdir -p "$d/reg/$c"
    printf 'license = "MIT OR Apache-2.0"\n' > "$d/reg/$c/Cargo.toml"
    echo "$c" > "$d/reg/$c/LICENSE-MIT"
  done
  cat > "$d/stubs/uname" <<EOT
#!/bin/sh
echo $os
EOT
  cat > "$d/stubs/rustc" <<EOT
#!/bin/sh
echo "rustc \$*" >> "$d/log"
case "\$1" in
  --print) echo "$d/sysroot" ;;
  --version) echo "rustc 1.99.0-nightly (fake 2026-08-15)" ;;
  -vV) echo "rustc 1.99.0-nightly"; echo "host: aarch64-apple-darwin" ;;
esac
EOT
  cat > "$d/stubs/cargo" <<EOT
#!/bin/bash
echo "cargo \$*" >> "$d/log"
case "\$1" in
  fetch) echo lock > Cargo.lock ;;
  tree) printf 'foo v1.0.0\nbar v2.1.0\n' ;;
  metadata)
    m=\${@: -1}
    dep=\$(sed -En 's/^([a-z_0-9-]+) = \{ version = "=([^"]+)".*/\1-\2/p' "\$m")
    echo "{\"packages\":[{\"manifest_path\":\"$d/reg/\$dep/Cargo.toml\"}]}" ;;
esac
EOT
  chmod +x "$d/stubs/"*
  # Darwin: notices.sh takes rustup's rustc and cargo from CARGO_HOME/bin.
  mkdir -p "$d/cargo_home/bin"; ln -s ../../stubs/rustc "$d/cargo_home/bin/rustc"; ln -s ../../stubs/cargo "$d/cargo_home/bin/cargo"
  # The real HOME's mac-env.sh checks find GNU tools; stubs come first only for uname, rustc and cargo.
  (cd "$d" && env -i HOME="$HOME" CARGO_HOME="$d/cargo_home" PATH="$d/stubs:$gnu:/usr/bin:/bin" \
    "$brew/bin/bash" rattle/bootstrap/notices.sh > "$d/stdout" 2> "$d/stderr") || { echo "run $i failed:"; cat "$d/stderr"; exit 1; }
  # The work folder is a mktemp name, so it is taken out of the log.
  sed -Ei 's|/tmp/tmp\.[A-Za-z0-9]+|WORK|g; s|'"$d"'|D|g' "$d/log"
  sed -Ei 's|'"$d"'|D|g' "$d/rattle/build/notices/README.md"
done
if [ "$os" = Linux ]; then
  for j in $(seq 2 $i); do
    diff "$out/1/log" "$out/$j/log" && diff -r "$out/1/rattle/build/notices" "$out/$j/rattle/build/notices" ||
      { echo "FAIL: run $j differs from run 1"; exit 1; }
  done
  grep -q 'x86_64-unknown-linux-musl' "$out/1/log" && grep -q "That toolchain's musl" "$out/1/rattle/build/notices/README.md" ||
    { echo "FAIL: the Linux run doesn't use musl"; exit 1; }
  echo "ok: $i run(s) on fake Linux, identical calls and notices"
else
  ! grep -q musl "$out/1/log" && ! grep -qi 'musl\|unwind' "$out/1/rattle/build/notices/README.md" &&
    grep -q -- '--target aarch64-apple-darwin' "$out/1/log" && grep -q 'hashbrown | 0.15.5' "$out/1/rattle/build/notices/README.md" ||
    { echo "FAIL: the Darwin run"; cat "$out/1/log"; exit 1; }
  echo "ok: fake Darwin run uses aarch64-apple-darwin, and its notices have no musl or unwinder rows"
fi
