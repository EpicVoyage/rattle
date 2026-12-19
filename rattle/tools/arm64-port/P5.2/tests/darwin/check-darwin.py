#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""check-darwin.py DARWIN_RT SDK_OUTPUT: each `const NAME: T = VALUE;` of std's sys/darwin.rt against the SDK's
value that darwin-check prints, and the repr(C) layout that darwin.rt's field order gives Timespec and Stat
against the SDK's offsets. Exit 0 only if all agree and every constant was checked."""
import re, sys

rt, sdk = open(sys.argv[1]).read(), open(sys.argv[2]).read().splitlines()
values = {}
for line in sdk:
    parts = line.split()
    if len(parts) == 2:
        values[parts[0]] = int(parts[1])
bad = checked = 0
for name, value in re.findall(r"pub\(crate\) const ([A-Z_]+): (?:i32|u32|usize) = (-?0x[0-9a-f_]+|-?[0-9_]+);", rt):
    got = int(value.replace("_", ""), 0)
    if name not in values:
        print(f"no SDK value for {name}"); bad += 1; continue
    checked += 1
    if values[name] != got:
        print(f"{name}: darwin.rt {got}, SDK {values[name]}"); bad += 1
missing = sorted(set(values) - set(re.findall(r"pub\(crate\) const ([A-Z_]+):", rt)))
for name in missing:
    print(f"the SDK check prints {name}, which darwin.rt doesn't declare"); bad += 1

# repr(C) layout of a struct of the given field types, in order.
SIZES = {"i64": 8, "u64": 8, "i32": 4, "u32": 4, "u16": 2, "Timespec": 16, "[i64; 2]": 16}
ALIGN = {"i64": 8, "u64": 8, "i32": 4, "u32": 4, "u16": 2, "Timespec": 8, "[i64; 2]": 8}
def layout(struct):
    body = re.search(r"pub\(crate\) struct %s \{(.*?)\n\}" % struct, rt, re.S).group(1)
    fields = re.findall(r"pub\(crate\) ([a-z_]+): ([^,]+),", body)
    at, out, align = 0, {}, 1
    for name, ty in fields:
        a = ALIGN[ty]; at = (at + a - 1) // a * a; out[name] = at; at += SIZES[ty]; align = max(align, a)
    return (at + align - 1) // align * align, out
for line in sdk:
    if line.startswith("layout "):
        words = line.split()
        struct = {"timespec": "Timespec", "stat": "Stat"}[words[1]]
        sdk_fields = dict(zip(words[2::2], map(int, words[3::2])))
        size, fields = layout(struct)
        checked += 1
        if size != sdk_fields.pop("sizeof"):
            print(f"{struct}: size {size}, SDK's differs"); bad += 1
        for name, at in sdk_fields.items():
            if fields.get(name) != at:
                print(f"{struct}.{name}: offset {fields.get(name)} in darwin.rt, {at} in the SDK"); bad += 1
        extra = set(fields) - set(sdk_fields) - {"padding"}
        if extra:
            print(f"{struct}: fields not in the SDK check: {sorted(extra)}"); bad += 1
print(f"{checked} constants and layouts checked, {bad} differ")
sys.exit(1 if bad else 0)
