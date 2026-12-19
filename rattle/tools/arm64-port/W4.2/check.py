# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

"""check.py DIR: W4.2's reference check of what the native arm64 app wrote in DIR (whole.elf,
patched.elf, patches.txt), with an ELF reader of its own (standard library only).

- whole.elf is an x86-64 ELF executable whose loaded segments are aligned to 4096 (image.rt's
  LOAD_ALIGNMENT), not 16 KiB, though the host that made it has 16 KiB pages.
- patched.elf is whole.elf with the patches written over it in order, and has the same size.
- The last patch is the build id: its 8 bytes are the value of the PT_NOTE's NT_GNU_BUILD_ID note
  ("GNU", type 3, 8 bytes) and differ from whole.elf's.
- One patch is an x86 `jmp rel32` (0xe9) whose target lies in an executable PT_LOAD segment.

Exits 0 if all hold. A damaged copy of the input must fail it (run.sh does that as a negative control).
"""

import os
import struct
import sys

PT_LOAD, PT_NOTE, PF_X, EM_X86_64, NT_GNU_BUILD_ID = 1, 4, 1, 62, 3


def segments(elf):
    phoff, = struct.unpack_from("<Q", elf, 32)
    phentsize, phnum = struct.unpack_from("<HH", elf, 54)
    for i in range(phnum):
        p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from(
            "<IIQQQQQQ", elf, phoff + i * phentsize)
        yield dict(type=p_type, flags=p_flags, offset=p_offset, vaddr=p_vaddr, filesz=p_filesz,
                   memsz=p_memsz, align=p_align)


def main(folder):
    whole = open(os.path.join(folder, "whole.elf"), "rb").read()
    patched = open(os.path.join(folder, "patched.elf"), "rb").read()
    patches = []
    for line in open(os.path.join(folder, "patches.txt")):
        offset, data = line.split()
        patches.append((int(offset), bytes.fromhex(data)))
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok &= bool(cond)
        print("%s %s%s" % ("pass" if cond else "FAIL", name, (": " + detail) if detail else ""))

    check("ELF64 little-endian x86-64", whole[:4] == b"\x7fELF" and whole[4] == 2 and whole[5] == 1 and
          struct.unpack_from("<H", whole, 18)[0] == EM_X86_64,
          "e_machine %d" % struct.unpack_from("<H", whole, 18)[0])
    segs = list(segments(whole))
    loads = [s for s in segs if s["type"] == PT_LOAD]
    aligns = sorted({s["align"] for s in loads})
    check("PT_LOAD aligned to 4096", loads and aligns == [4096] and
          all((s["offset"] - s["vaddr"]) % 4096 == 0 for s in loads), "p_align %s, %d loads" % (aligns, len(loads)))

    rebuilt = bytearray(whole)
    for offset, data in patches:
        rebuilt[offset:offset + len(data)] = data
    check("patched.elf = whole.elf + patches, same size", bytes(rebuilt) == patched and len(patched) == len(whole),
          "%d patches, %d bytes" % (len(patches), len(patched)))

    notes = [s for s in segs if s["type"] == PT_NOTE]
    place = None
    if len(notes) == 1:
        o = notes[0]["offset"]
        namesz, descsz, ntype = struct.unpack_from("<III", whole, o)
        if namesz == 4 and descsz == 8 and ntype == NT_GNU_BUILD_ID and whole[o + 12:o + 16] == b"GNU\0":
            place = o + 16
    last = patches[-1] if patches else (None, b"")
    check("last patch is the build id", place is not None and last[0] == place and len(last[1]) == 8 and
          patched[place:place + 8] == last[1] and whole[place:place + 8] != last[1],
          "note value at %s, last patch at %s: %s -> %s" % (
              place, last[0], whole[place:place + 8].hex() if place else "?", last[1].hex()))

    jumps = []
    for offset, data in patches:
        if len(data) == 5 and data[0] == 0xE9:
            rel, = struct.unpack_from("<i", data, 1)
            target = (offset + 5 + rel) % (1 << 64)
            inside = any(s["flags"] & PF_X and s["vaddr"] <= target < s["vaddr"] + s["memsz"] for s in loads)
            jumps.append((offset, target, inside))
    check("a jmp rel32 into executable code", jumps and all(j[2] for j in jumps),
          ", ".join("%#x -> %#x" % (a, b) for a, b, _ in jumps))
    print("all passed" if ok else "failed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
