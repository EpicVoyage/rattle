#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""move-calls.py STD_SRC CALL[,CALL...] FILE...: in each FILE (relative to the library folder), every
`linux::CALL(` (and `intrinsics::CALL(` for intrinsics calls given as raw:CALL) becomes `sys::CALL(` (or
`sys::raw::CALL(`). It adds `use crate::sys;` if the file has none, and drops `use crate::os::linux;` once no
`linux::` is left. It prints each file's count, and fails if a file had none."""
import re, sys

lib, calls, files = sys.argv[1], sys.argv[2].split(","), sys.argv[3:]
bad = 0
for f in files:
    path = lib + "/" + f
    s = open(path).read()
    n = 0
    for c in calls:
        if c.startswith("raw:"):
            c = c[4:]
            s, k = re.subn(r"\bintrinsics::%s\(" % c, "sys::raw::%s(" % c, s)
        else:
            s, k = re.subn(r"\b(?:crate::os::)?linux::%s\(" % c, "sys::%s(" % c, s)
        n += k
    if n and not re.search(r"^use crate::sys(::\{|;|::\w)", s, re.M) and "use crate::sys;" not in s:
        # after the last top-level `use crate::` line
        lines = s.split("\n")
        last = max(i for i, l in enumerate(lines) if l.startswith("use "))
        lines.insert(last + 1, "use crate::sys;")
        s = "\n".join(lines)
    if not re.search(r"\blinux::", s):
        s = s.replace("use crate::os::linux;\n", "")
    open(path, "w").write(s)
    print("%s: %d" % (f, n))
    bad |= n == 0
sys.exit(bad)
