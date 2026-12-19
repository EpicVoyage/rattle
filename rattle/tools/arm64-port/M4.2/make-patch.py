#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""make-patch.py HEAD_DIR TREE_DIR OUT (M4.2: W8.5's, but a `build` or `target` folder is skipped only
if it holds no BUILD.bazel, so the crates compiler/backend/build/* and codegen/optimizing/x86/target are in it): writes one unified diff (a/ and b/ paths from the repository root)
from HEAD_DIR (a `git archive HEAD` of the repository) to TREE_DIR (W8.5's tree), over rattle/compiler,
rattle/library, rattle/third_party, .github and rattle/bootstrap/steps.sh, skipping generated folders (build/) and broken links.
`git apply` takes it at the root of a HEAD checkout."""
import os, subprocess, sys

head, tree, out = sys.argv[1:4]
ROOTS = ["rattle/compiler", "rattle/library", "rattle/third_party", ".github"]
# W6.1's patch also changes this script. The rest of the tree outside ROOTS is an older snapshot of the
# working copy (tools/, reference/ and the like), which no build reads, and is left out.
FILES = ["rattle/bootstrap/steps.sh"]

def files(base):
    found = set()
    for root in ROOTS:
        top = os.path.join(base, root)
        for d, dirs, fs in os.walk(top):
            dirs[:] = [x for x in dirs if x != "__pycache__" and (x not in ("build", "target")
                       or os.path.exists(os.path.join(d, x, "BUILD.bazel")))]
            for f in fs:
                p = os.path.join(d, f)
                if os.path.islink(p) and not os.path.exists(p):
                    continue
                found.add(os.path.relpath(p, base))
    for f in FILES:
        if os.path.exists(os.path.join(base, f)):
            found.add(f)
    return found

a, b = files(head), files(tree)
chunks = []
for rel in sorted(a | b):
    pa, pb = os.path.join(head, rel), os.path.join(tree, rel)
    ina, inb = rel in a, rel in b
    if ina and inb:
        if os.path.islink(pa) or os.path.islink(pb):
            # A link (sparse_file's root) is the same link on both sides; its target is diffed itself.
            if os.path.islink(pa) and os.path.islink(pb) and os.readlink(pa) == os.readlink(pb):
                continue
            sys.exit("a link differs: %s" % rel)
        if open(pa, "rb").read() == open(pb, "rb").read():
            continue
    left = pa if ina else "/dev/null"
    right = pb if inb else "/dev/null"
    la = "a/" + rel if ina else "/dev/null"
    lb = "b/" + rel if inb else "/dev/null"
    p = subprocess.run(["diff", "-u", "--label", la, "--label", lb, left, right], capture_output=True)
    if p.returncode not in (0, 1):
        sys.exit("diff failed on %s: %s" % (rel, p.stderr.decode()))
    text = p.stdout.decode()
    if not ina:
        text = "new file mode 100644\n" + text
    chunks.append("diff --git a/%s b/%s\n%s" % (rel, rel, text))
open(out, "w").write("".join(chunks))
print("%d files in the patch" % len(chunks))
for c in chunks:
    print("  " + c.split("\n", 1)[0].split(" b/", 1)[1])
