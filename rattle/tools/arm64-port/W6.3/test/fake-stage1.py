#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""A stand-in for the stage-1 compiler, for testing selfbuild.py's scheduling and keys in seconds.

It takes the same options as a real step (STEP --library-crates L --crate-name N --output F
[--interface I --codegen-interface C]... [--baseline] ROOT) and writes F: a hash of the step, the
crate's root file and every dependency file it was given, so an interface changes when the crate's root
or an interface below it changes, as a real one may. Lines with FAKE_BODY are body only: they are left
out of the interface and the codegen interface, as a function body is. Lines with FAKE_CODEGEN are left
out of the interface only (like a const fn's body, whose MIR is in the codegen interface); blank lines
are left out of both. With
FAKE_CUTOFF=1 the two interfaces hash only the crate's own text, not the dependency files: an interface
below then never reaches the ones above (a crate that copies nothing of its dependencies). A root that
contains FAKE_FAIL fails. It records each run (start, end, pid) in $FAKE_LOG to check how many ran at
once.
"""
import hashlib
import os
import sys
import time

args = sys.argv[1:]
step = args.pop(0)
out, deps, name = None, [], None
i = 0
while i < len(args):
    a = args[i]
    if a in ("--output", "--interface", "--codegen-interface", "--library-crates", "--crate-name"):
        v = args[i + 1]
        if a == "--output":
            out = v
        elif a == "--crate-name":
            name = v
        elif a != "--library-crates":
            deps.append(v)
        i += 2
    elif a.startswith("--"):
        i += 1
    else:
        root = a
        i += 1
log = os.environ.get("FAKE_LOG")
if log:
    with open(log, "a") as f:
        f.write("start %f %d %s %s\n" % (time.time(), os.getpid(), name, step))
time.sleep(float(os.environ.get("FAKE_SLEEP", "0.05")))
src = open(root, "rb").read()
if b"FAKE_FAIL" in src:
    sys.stderr.write("error: fake failure in %s\n" % root)
    sys.exit(1)
if step in ("interface", "codegen-interface"):
    drop = (b"FAKE_BODY",) if step == "codegen-interface" else (b"FAKE_BODY", b"FAKE_CODEGEN")
    src = b"\n".join(l for l in src.split(b"\n") if l.strip() and not any(m in l for m in drop))
h = hashlib.sha256(step.encode() + b"\0" + src)
for d in deps:
    if step == "object" or os.environ.get("FAKE_CUTOFF") != "1":
        h.update(open(d, "rb").read())
with open(out, "w") as f:
    f.write(h.hexdigest() + "\n")
if log:
    with open(log, "a") as f:
        f.write("end %f %d %s %s\n" % (time.time(), os.getpid(), name, step))
