#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# add-a64-targets.py RATTLE FILE.crates [LIST]: in every crate root of FILE.crates whose first `#![targets(...)]`
# line says `"x86_64-linux"` alone, makes it `#![targets("x86_64-linux", "aarch64-macos")]` (the form of
# W8.4/W8.5's 47 roots). Writes the changed roots as path:line to LIST (default: stdout). Idempotent: a
# root that already lists aarch64-macos, or names no targets (the edition's default, both), is left as it is.
import os, re, sys
rattle, crates = sys.argv[1:3]
out = open(sys.argv[3], "w") if len(sys.argv) > 3 else sys.stdout
OLD, NEW = '#![targets("x86_64-linux")]', '#![targets("x86_64-linux", "aarch64-macos")]'
for line in open(crates):
    parts = line.split()
    if not parts:
        continue
    root = parts[1]
    lines = open(root).read().split("\n")
    for i, l in enumerate(lines):
        if re.match(r"#!\[targets\(", l):
            if l == OLD:
                lines[i] = NEW
                open(root, "w").write("\n".join(lines))
                print("%s:%d" % (os.path.relpath(root, rattle), i + 1), file=out)
            break
