#!/usr/bin/env python3
# add-targets.py RATTLE ROOT...: puts `#![targets("x86_64-linux")]` after the leading comment block of
# each crate root that names no targets, with a blank line on either side. Idempotent.
import re, sys
rattle = sys.argv[1]
for root in sys.argv[2:]:
    path = f"{rattle}/{root}"
    lines = open(path).read().split("\n")
    if any(re.match(r"#!\[targets\(", l) for l in lines):
        print("has targets:", root); continue
    # the license, a blank line and the crate's `//!` text: past every comment and blank line on top,
    # then back to the last comment
    i = 0
    while i < len(lines) and (lines[i].startswith("//") or lines[i] == ""):
        i += 1
    while i > 0 and lines[i - 1] == "":
        i -= 1
    rest = lines[i:]
    if rest and rest[0] != "":
        rest = [""] + rest
    out = lines[:i] + ["", '#![targets("x86_64-linux")]'] + rest
    open(path, "w").write("\n".join(out))
    print("added:", root)
