#!/usr/bin/env bash
# stage2.sh TREE STORE OUT: the rest of bootstrap.sh's "Stage 2" after the crates, on the Mac, with the
# native x86-emitting stage 1 and the outputs that selfbuild.py left in STORE (its last-build.json):
#   1. `shims` of compiler/antt (antt.shims, the Rust side of antt's extern "Rust" imports);
#   2. `imports` over every object (rattle.imports, the ELF object with `main` and the shims' table);
#   3. the image: steps.sh's lay_out_image + build_image, cross-compiled for x86_64-unknown-linux-musl
#      with antt's pinned nightly (rustup's proxy) and scripts/for-musl-mac.sh as RUSTC_WRAPPER (build scripts for the Mac; rust-lld links the image);
#   4. `link --unproved --image` (steps.sh's link), giving OUT/rattle, an x86-64 Linux ELF;
#   and, as a control, `link --unproved` without the image (what selfbuild.py --link runs).
# Each compiler step and cargo run under the slot .buildlock-e (taken with mkdir, removed on every exit
# path), at nice 10. Cargo gets -j 4.
set -euo pipefail
tree=$(cd "$1" && pwd -P); store=$(cd "$2" && pwd -P); mkdir -p "$3"; out=$(cd "$3" && pwd -P)
W=/Volumes/StorSSD/rattle/scratch/w9-W9.1
stage1=$W/stage1/bootstrap
slot=/Volumes/StorSSD/rattle/.buildlock-e
libs=core,os,access,heap,global,alloc,std
have_slot=
take() { until mkdir "$slot" 2>/dev/null; do sleep 5; done; have_slot=yes; }
give() { [ -z "$have_slot" ] || rmdir "$slot" 2>/dev/null || true; have_slot=; }
trap give EXIT
trap 'exit 130' INT TERM HUP

# The store's outputs of the last build: NAME KEY_DIR, and the graph's dependencies of antt.
paths() { python3 - "$store" <<'PY'
import json, os, sys
store = sys.argv[1]
last = json.load(open(os.path.join(store, "last-build.json")))
for r in last["crates"]:
    if r["verdict"] != "ok":
        sys.exit("error: %s is %s" % (r["crate"], r["verdict"]))
    print(r["crate"], os.path.join(store, "crates", r["crate"], r["key"]))
PY
}
declare -A dir
while read -r name d; do dir[$name]=$d; done < <(paths)
deps=$(python3 "$tree/rattle/tools/arm64-port/W6.3/selfbuild.py" --rattle "$tree/rattle" --top compiler/cli/rattle graph |
  awk '$1 == "antt" { sub(/.*<- */, ""); print }')
objects=()
for name in "${!dir[@]}"; do objects+=("${dir[$name]}/$name.object"); done
IFS=$'\n' objects=($(printf '%s\n' "${objects[@]}" | sort)); unset IFS

run() {  # run LOG COMMAND...: one compiler step under the slot, timed
  local log=$1; shift
  take
  set +e
  /usr/bin/time -l nice -n 10 "$@" > "$log" 2>&1
  local status=$?
  set -e
  give
  echo "$(basename "$log" .log): exit $status, $(awk '/real/ { print $1 " s" } /maximum resident/ { printf ", RSS %d MB", $1 / 1048576 }' "$log")"
  return $status
}

options=()
for d in $deps; do options+=(--interface "${dir[$d]}/$d.interface" --codegen-interface "${dir[$d]}/$d.codegen-interface"); done
run "$out/shims.log" "$stage1" shims --library-crates $libs --crate-name antt --output "$out/antt.shims" \
  --target x86_64-linux "${options[@]}" "$tree/rattle/compiler/antt/src/lib.rt"
run "$out/imports.log" "$stage1" imports --library-crates $libs --crate-name rattle --output "$out/rattle.imports" \
  --target x86_64-linux "${objects[@]}"
run "$out/link-noimage.log" "$stage1" link --library-crates $libs --crate-name rattle --output "$out/rattle-noimage" \
  --target x86_64-linux --unproved "${objects[@]}" || true

# lay_out_image and build_image, in OUT/cargo; the links are absolute, the target folder is OUT/cargo/target.
ws=$out/cargo/image
mkdir -p "$ws"
install -m 644 "$tree/rattle/bootstrap/image/Cargo.toml" "$tree/rattle/bootstrap/image/"*.rs "$tree/antt/Cargo.lock" "$ws"
ln -sfn "$tree/antt" "$ws/antt"
ln -sfn "$tree/rattle/compiler/antt-facade" "$ws/facade"
cp "$out/antt.shims" "$out/rattle.imports" "$ws"
RUSTFLAGS=$(grep -o -- '-C[^"]*' "$tree/rattle/bazel/rust.bzl" | xargs)
take
set +e
(cd "$tree/antt" && env -i PATH="$HOME/.cargo/bin:/usr/bin:/bin" HOME="$HOME" RUSTFLAGS="$RUSTFLAGS" \
  RUSTC_WRAPPER="$W/scripts/for-musl-mac.sh" \
  /usr/bin/time -l nice -n 10 "$HOME/.cargo/bin/cargo" rustc --release --offline -j 4 --target x86_64-unknown-linux-musl \
  --target-dir "$out/cargo/target" --manifest-path "$ws/Cargo.toml" --bin image -- -Lnative=. -Clink-arg=--build-id=sha1) \
  > "$out/image.log" 2>&1
status=$?
set -e
give
echo "image: exit $status, $(awk '/real/ { print $1 " s" }' "$out/image.log")"
[ $status = 0 ] || { tail -30 "$out/image.log"; exit 1; }
image=$out/cargo/target/x86_64-unknown-linux-musl/release/image
awk 'NR == FNR { known[$0]; next } /^(source|checksum) / && !($0 in known) { print; found = 1 } END { exit found }' \
  "$tree/antt/Cargo.lock" "$ws/Cargo.lock" || { echo "error: the image's lock file has crates that antt's lacks"; exit 1; }

run "$out/link.log" "$stage1" link --library-crates $libs --crate-name rattle --output "$out/rattle.link" \
  --target x86_64-linux --unproved --image "$image" "${objects[@]}"
mv "$out/rattle.link" "$out/rattle"; chmod +x "$out/rattle"
file "$image" "$out/rattle"; shasum -a 256 "$image" "$out/rattle"; ls -l "$image" "$out/rattle"
