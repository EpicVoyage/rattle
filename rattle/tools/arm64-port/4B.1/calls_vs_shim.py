#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""4B.1: checks that calls.rt's table, which the macOS runtime's system call routines use, speaks the
same numbers as the shim (compiler/backend/runtime/darwin/shim.h), which answers them as x86-64 Linux.

calls.rt gives (name, number, narrow). Several names share a number (setsockopt_linger is 54,
setsockopt). The shim's RATTLE_LINUX_CALLS(X) lists X(number, name). A row agrees when the shim's name
for that number is the row's name, or a prefix of it at '_' (setsockopt for setsockopt_linger, prctl
for prctl_get_name, close_range for close_range_cloexec). A number the shim lacks is listed: the shim
answers ENOSYS there, which std handles as Linux would for a call that a kernel doesn't have.

Notes narrow masks with bits beyond the six arguments: both runtimes ignore those bits (lib.rt's
clear_if_odd stops at narrow / 32, macos_arm64/routines.rt's loop at bit 5), so they agree there.

    python3 -I tools/arm64-port/4B.1/calls_vs_shim.py [calls.rt] [shim.h] [--mutate]

--mutate swaps statx's number for getdents64's in the parsed table, a negative control that must fail.
"""

import re
import sys

ROOT = "/Volumes/StorSSD/rattle/rattle/compiler/backend/runtime"


def calls_table(path):
    text = open(path).read()
    rows = re.findall(r'\("([a-z0-9_]+)",\s*(\d+),\s*(\d+)\)', text)
    return [(n, int(k), int(m)) for n, k, m in rows]


def shim_table(path):
    text = open(path).read()
    start = text.index("#define RATTLE_LINUX_CALLS(X)")
    end = text.index("\n\n", start)
    return {int(k): n for k, n in re.findall(r"X\((\d+),\s*([a-z0-9_]+)\)", text[start:end])}


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    calls_path = args[0] if args else f"{ROOT}/src/calls.rt"
    shim_path = args[1] if len(args) > 1 else f"{ROOT}/darwin/shim.h"
    rows = calls_table(calls_path)
    shim = shim_table(shim_path)
    if "--mutate" in argv:
        rows = [(n, 217 if n == "statx" else k, m) for n, k, m in rows]

    bad, absent, notes = [], [], []
    for name, number, narrow in rows:
        if narrow >= 64:
            notes.append(f"{name}: narrow {narrow} has bits beyond the six arguments, which both ignore")
        known = shim.get(number)
        if known is None:
            absent.append(f"{name}({number})")
            continue
        if not (name == known or name.startswith(known + "_")):
            bad.append(f"{name}: number {number} is {known} in the shim")
    print(f"calls.rt rows {len(rows)}, distinct numbers {len({k for _, k, _ in rows})}, shim numbers {len(shim)}")
    print(f"rows whose number the shim lacks ({len(absent)}, ENOSYS there): {' '.join(absent)}")
    for line in notes:
        print("NOTE", line)
    for line in bad:
        print("MISMATCH", line)
    print(f"mismatches {len(bad)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
