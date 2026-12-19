#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""local_symbol.py IN.o NAME OUT.o: copies a Mach-O object with the N_EXT bit of symbol NAME cleared, so
that ld sees it as local: W5.B's negative control of the exports that link/src/macho/symbols.rt writes."""
import struct
import sys

LC_SYMTAB = 0x2
N_EXT = 0x01


def main():
    source, name, target = sys.argv[1], sys.argv[2].encode(), sys.argv[3]
    data = bytearray(open(source, "rb").read())
    magic, _, _, _, ncmds, _, _, _ = struct.unpack_from("<IiiIIIII", data, 0)
    assert magic == 0xFEEDFACF, "not a 64-bit Mach-O"
    offset, found = 32, 0
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", data, offset)
        if cmd == LC_SYMTAB:
            symoff, nsyms, stroff, _ = struct.unpack_from("<IIII", data, offset + 8)
            for index in range(nsyms):
                entry = symoff + 16 * index
                strx, n_type = struct.unpack_from("<IB", data, entry)
                end = data.index(0, stroff + strx)
                if bytes(data[stroff + strx:end]) == name:
                    assert n_type & N_EXT, "already local"
                    data[entry + 4] = n_type & ~N_EXT
                    found += 1
        offset += size
    if found != 1:
        sys.exit(f"local_symbol.py: {found} symbols named {name.decode()}")
    open(target, "wb").write(data)


if __name__ == "__main__":
    main()
