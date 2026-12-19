#!/usr/bin/env python3
# graph-info.py RATTLE GRAPH_RATTLE GRAPH_BOOTSTRAP: one row per crate of compiler/cli/rattle's closure,
# as TSV: name level new(yes/no) dir rt_files rt_lines antt_lines targets special
# GRAPH_* are `selfbuild.py graph` outputs (name LEVEL root <- deps...).
import os, re, sys

rattle, gr, gb = sys.argv[1:4]

def read(path):
    rows = []
    for line in open(path):
        left, _, deps = line.partition("<-")
        name, level, root = left.split()
        rows.append((name, level, root, deps.split()))
    return rows

boot = {r[0] for r in read(gb)}
for name, level, root, deps in read(gr):
    src = os.path.dirname(os.path.join(rattle, root))
    crate_dir = os.path.dirname(src)
    if root.startswith("build/"):
        build_dir = os.path.join(rattle, crate_dir[len(os.path.join(rattle, "build/")):])
    else:
        build_dir = crate_dir
    rt_files = rt_lines = 0
    for d, _, fs in os.walk(src, followlinks=True):
        for f in fs:
            if f.endswith(".rt"):
                rt_files += 1
                with open(os.path.join(d, f), errors="replace") as h:
                    rt_lines += sum(1 for _ in h)
    antt_lines = 0
    for sub in ("specs", "proofs"):
        p = os.path.join(build_dir, sub)
        for d, _, fs in os.walk(p, followlinks=True):
            for f in fs:
                if f.endswith(".antt"):
                    with open(os.path.join(d, f), errors="replace") as h:
                        antt_lines += sum(1 for _ in h)
    text = open(os.path.join(rattle, root), errors="replace").read()
    m = re.search(r'#!\[targets\(([^)]*)\)\]', text)
    targets = m.group(1).replace('"', '').replace(' ', '') if m else "(default)"
    build = open(os.path.join(build_dir, "BUILD.bazel")).read()
    special = []
    for key, label in (("genrule(", "genrule"), ("printed_crate(", "printed_crate"), ("rust_deps", "rust_deps"),
                       ("cc_deps = [\"", "cc_deps"), ("rattle_binary(", "binary")):
        if key in build:
            special.append(label)
    if root.startswith("build/"):
        special.append("generated-root")
    print("\t".join(map(str, [name, level, "no" if name in boot else "yes",
                              os.path.relpath(build_dir, rattle), rt_files, rt_lines, antt_lines, targets,
                              ",".join(special) or "-"])))
