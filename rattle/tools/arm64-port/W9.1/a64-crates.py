#!/usr/bin/env python3
# a64-crates.py RATTLE GRAPH > FILE.crates: compiler/cli/rattle's graph (a `selfbuild.py graph` output) as a
# .crates file with W6.1's/W8.4's swap: `assembler` is the A64 assembler (compiler/backend/arm64/assembler,
# the x86-shaped API that lowers to A64), with its BUILD deps, and arm64_encode is added. Nothing else
# changes, so every crate above the assembler is type checked against the A64 one.
import os, sys
rattle, graph = sys.argv[1:3]
rows = []
for line in open(graph):
    left, _, deps = line.partition("<-")
    name, _, root = left.split()
    rows.append([name, os.path.join(rattle, root)] + deps.split())
for r in rows:
    if r[0] == "assembler":
        print("arm64_encode", os.path.join(rattle, "compiler/backend/arm64/encode/src/lib.rt"), "core std")
        r[1:] = [os.path.join(rattle, "compiler/backend/arm64/assembler/src/lib.rt"), "core", "arm64_encode", "object", "limits", "std"]
    print(" ".join(r))
