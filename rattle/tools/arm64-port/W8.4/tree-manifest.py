#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""tree-manifest.py TREE CRATES BASE CHANGED > TREE.md: the W8.4 tree's file list and hashes.

TREE is the tree folder (with rattle/ in it), CRATES its .crates list, BASE the shared tree it was copied
from (scratch/w8-src/tree), CHANGED a file of "crate path" lines (the roots given aarch64-macos). It lists the
changed files (sha256 before and after), the generated crates, then every file of each crate's source folder
(the folder of its root, what selfbuild.py's key hashes: a symbolic link as its target path and the file it
points to), with its sha256, and selfbuild.py's folder hash per crate.
"""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util

spec = importlib.util.spec_from_file_location("selfbuild", os.path.join(os.path.dirname(os.path.abspath(__file__)), "selfbuild.py"))
selfbuild = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selfbuild)


def sha(p):
    return selfbuild.sha256_file(p) if os.path.isfile(p) else "missing"


def main():
    tree, crates, base, changed = sys.argv[1:5]
    tree, base = os.path.abspath(tree), os.path.abspath(base)
    rows = [l.split() for l in open(crates) if l.strip()]
    out = []
    w = out.append
    w("# W8.4's tree: file list and hashes\n")
    w("The tree that C2 compiled for `aarch64-macos`, and that W8.1's stage1b must compile for the comparison to")
    w("hold. Made by `tree-manifest.py` (in this folder) from `%s`.\n" % tree)
    w("- Base: `scratch/w8-src/tree`, git archive of HEAD plus W6.1's patch; its HEAD file: `%s`."
      % " ".join(open(os.path.join(os.path.dirname(base), "HEAD")).read().split()))
    w("- Change: `#![targets(\"x86_64-linux\")]` became `#![targets(\"x86_64-linux\", \"aarch64-macos\")]` in the")
    w("  roots of 47 crates and in `listings/line.rt`, the head of the generated crate table_listings; and")
    w("  `relocations-subtractor.diff` in link's `macho/format.rt` and `macho/relocations.rt` (a recipe's 64-bit")
    w("  distance to an item outside `__text` as a SUBTRACTOR and UNSIGNED pair). Those %d files are below and in" % sum(1 for _ in open(changed)))
    w("  `patch.diff`; nothing else in the sources.")
    w("- Generated crates: `generate.sh` (W6.3's, which also extracts `assembler()`) with `RATTLE_TARGET=aarch64-macos`.")
    w("- Crate list: `tree.crates` (W6.1's 58 crates, same names, order and dependencies, roots under this tree).\n")
    w("## Changed files\n")
    w("| crate | file | sha256 before | sha256 after |")
    w("|---|---|---|---|")
    for line in open(changed):
        name, rel = line.split()
        path = os.path.join(tree, rel)
        real = os.path.realpath(path)
        relreal = os.path.relpath(real, tree)
        w("| %s | `%s`%s | `%s` | `%s` |" % (name, relreal, " (via `%s`)" % rel if relreal != rel else "",
                                             sha(os.path.join(base, relreal)), sha(real)))
    w("\n## Generated files\n")
    w("| file | sha256 |")
    w("|---|---|")
    for rel in ("rattle/build/compiler/backend/abi/tables/listings/src/lib.rt",
                "rattle/build/compiler/proving/logic-hashes/src/lib.rt",
                "rattle/build/compiler/cli/source-hash/src/lib.rt"):
        w("| `%s` | `%s` |" % (rel, sha(os.path.join(tree, rel))))
    w("\n## Per crate: selfbuild.py's folder hash\n")
    w("| crate | source folder | files | folder hash |")
    w("|---|---|---|---|")
    total = hashlib.sha256()
    for name, root, *_ in rows:
        folder = os.path.dirname(root)
        h, n = selfbuild.folder_hash(folder)
        total.update(("%s %s\n" % (name, h)).encode())
        w("| %s | `%s` | %d | `%s` |" % (name, os.path.relpath(folder, tree), n, h))
    w("\nsha256 over the lines `crate folder-hash` in this order: `%s`\n" % total.hexdigest())
    w("## Every file\n")
    w("`sha256  path` (path from the tree's top; `-> target` for a symbolic link, hashed as the file it points to).\n")
    w("```")
    for name, root, *_ in rows:
        folder = os.path.dirname(root)
        entries = []
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames.sort()
            for fn in filenames:
                entries.append(os.path.join(dirpath, fn))
        for p in sorted(entries):
            rel = os.path.relpath(p, tree)
            link = " -> " + os.readlink(p) if os.path.islink(p) else ""
            w("%s  %s%s" % (sha(p), rel, link))
    w("```")
    print("\n".join(out))


if __name__ == "__main__":
    main()
