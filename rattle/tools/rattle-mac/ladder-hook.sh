#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# ladder-hook.sh CRATES OUTPUT: the compiler command of tools/arm64-ladder/run.sh, as W8.2's native-a64.sh,
# but through build.sh, so that a program with Bazel's `rust_deps` or `cc_deps` gets its Rust and C side:
#     tools/arm64-ladder/run.sh -c CATALOG -r m2.9 -- tools/rattle-mac/ladder-hook.sh
#
# The program's catalog row (LADDER_DIR/program.json) names those labels in `flags`, and its `crates` the
# labels of the Rattle crates below it, whose rules may have their own (tests/ffi/probes). They are read from
# the packages' BUILD.bazel (crates.py bazel and bazel-crates: rust_library -> `NAME rust:FILE edition=YEAR`,
# cc_library -> `NAME c:FILE...`) and put before CRATES' lines; `stack_size`, `table_space` and `foreign_stack` become
# `rattle link` options, as bazel/rules.bzl's _runtime_options gives them. Everything else is build.sh's.
#
# Variables: RATTLE_BIN (the native rattle), STORE (build.sh --store), JOBS (default 2), SLOT (default none:
# the caller holds the build slot), SELF_LINK=1 (build.sh --self-link), and build.sh's RUSTC, CARGO.
set -uo pipefail
[ $# = 2 ] || { echo "usage: ladder-hook.sh CRATES OUTPUT" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
manifest=$1 output=$2
folder=${LADDER_DIR:-$(dirname "$output")}
repo=${LADDER_REPO:-$(cd "$here/../.." && pwd)}
mkdir -p "$folder"

crates=$folder/hook.crates
link=()
python3 - "$folder/program.json" "$repo" "$here/crates.py" "$manifest" "$crates" > "$folder/hook.options" <<'EOF' || exit 1
import json, os, subprocess, sys
program_json, repo, helper, manifest, crates = sys.argv[1:]
try:
    p = json.load(open(program_json))
except OSError:
    p = {}
flags = p.get("flags", {})
labels = list(flags.get("rust_deps", [])) + list(flags.get("cc_deps", []))
lines = []
def run(*args):
    r = subprocess.run([sys.executable, helper] + list(args), capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr.strip())
    return r.stdout.splitlines()
# The foreign code of the crates below the program (a rattle_library's cc_deps), then the program's own.
lines += run("bazel-crates", repo, *p.get("crates", []))
if labels:
    lines += run("bazel", repo, os.path.join(repo, p["package"]), *labels)
names = set()
lines = [l for l in lines if not (l.split()[0] in names or names.add(l.split()[0]))]
with open(crates, "w") as f:
    for line in lines:
        f.write(line + "\n")
    f.write(open(manifest).read())
for name in ("foreign_stack", "stack_size", "table_space"):
    if flags.get(name):
        print("--%s %s" % (name.replace("_", "-"), flags[name]))
EOF
while IFS= read -r opt; do link+=(--link-option "$opt"); done < "$folder/hook.options"
grep -E ' (rust|c):' "$crates" | sed 's/^/ladder-hook: foreign: /' >&2
[ ${#link[@]} = 0 ] || echo "ladder-hook: link options $(tr '\n' ' ' < "$folder/hook.options")" >&2
opts=(--jobs "${JOBS:-2}" --work "$folder/build" --slot "${SLOT:-none}")
[ -z "${STORE:-}" ] || opts+=(--store "$STORE")
[ "${SELF_LINK:-0}" = 1 ] && opts+=(--self-link)
exec "$here/build.sh" "$crates" -o "$output" "${opts[@]}" ${link[@]+"${link[@]}"}
