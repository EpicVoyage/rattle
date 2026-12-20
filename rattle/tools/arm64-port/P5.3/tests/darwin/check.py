#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""check.py STD_SRC: builds check.c with the SDK, and compares each constant it prints with the same name's
`const NAME: T = VALUE;` in std's sys/macos/*.rt and os/darwin/process.rt (only Darwin's names: Linux's start
with L_). Layout sizes are compared with the same-named constants, plus these: a `struct kevent` is 32 bytes
with `data` at 16 (signals.rt's Event), and posix_spawn's two handles are pointers (8 bytes, process.rt)."""
import glob, os, re, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
src = sys.argv[1]
exe = os.path.join(tempfile.mkdtemp(), "check")
subprocess.check_call(["clang", "-arch", "arm64", "-Wall", "-o", exe, os.path.join(here, "check.c")])
sdk = dict(line.split() for line in subprocess.check_output([exe], text=True).splitlines())
sdk = {k: int(v) for k, v in sdk.items()}
extra = {"EVENT_BYTES": 32, "EVENT_DATA_AT": 16, "SIGSET_BYTES": 4, "POLLFD_BYTES": 8, "IOVEC_BYTES": 16,
         "POSIX_SPAWN_FILE_ACTIONS_BYTES": 8, "POSIX_SPAWNATTR_BYTES": 8}
files = sorted(glob.glob(os.path.join(src, "sys/macos/*.rt"))) + [os.path.join(src, "os/darwin/process.rt")]
const = re.compile(r"^\s*(?:pub\(crate\) )?const ([A-Z][A-Z0-9_]*): [a-z0-9]+ = (-?(?:0x[0-9a-f_]+|0o[0-7_]+|[0-9_]+));", re.M)
checked = differ = 0
for f in files:
    for name, value in const.findall(open(f).read()):
        if name.startswith("L_") or name not in sdk:
            continue
        v = int(value.replace("_", ""), 0)
        checked += 1
        if v != sdk[name]:
            differ += 1
            print("%s: %s is %d here, %d in the SDK" % (os.path.basename(f), name, v, sdk[name]))
for name, want in extra.items():
    checked += 1
    if sdk[name] != want:
        differ += 1
        print("layout %s: the .rt files assume %d, the SDK has %d" % (name, want, sdk[name]))
print("%d constants and layouts checked, %d differ" % (checked, differ))
sys.exit(1 if differ else 0)
