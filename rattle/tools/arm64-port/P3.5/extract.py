# Reads the linked Mach-O, nm's symbol addresses and linked.manifest, and writes linked.vectors:
#   kind place target nwords zero-words... linked-words...
# where the zero words are the clang-assembled twin with all immediates 0 and the linked words are
# what ld wrote at the site.
import struct
import subprocess
import sys

exe, manifest, out = sys.argv[1], sys.argv[2], sys.argv[3]
data = open(exe, "rb").read()

magic, cputype, _, _, ncmds, _, _, _ = struct.unpack_from("<IiiIIIII", data, 0)
assert magic == 0xFEEDFACF and cputype == 0x0100000C, "not an arm64 Mach-O"
sections = []
at = 32
for _ in range(ncmds):
    cmd, size = struct.unpack_from("<II", data, at)
    if cmd == 0x19:  # LC_SEGMENT_64
        nsects = struct.unpack_from("<I", data, at + 64)[0]
        s = at + 72
        for _ in range(nsects):
            addr, sz, off = struct.unpack_from("<QQI", data, s + 32)
            sections.append((addr, sz, off))
            s += 80
    at += size


def word(address):
    for addr, sz, off in sections:
        if addr <= address < addr + sz:
            return struct.unpack_from("<I", data, off + address - addr)[0]
    raise KeyError(hex(address))


symbols = {}
for line in subprocess.run(["nm", exe], capture_output=True, text=True, check=True).stdout.split("\n"):
    parts = line.split()
    if len(parts) == 3:
        symbols[parts[2]] = int(parts[0], 16)

with open(out, "w") as f:
    for line in open(manifest):
        name, kind, target, addend, zname, nwords = line.split()
        place = symbols[name]
        nwords = int(nwords)
        tgt = (symbols[target] + int(addend)) % (1 << 64)
        if zname == "None":
            zero = [0] * nwords
        else:
            zero = [word(symbols[zname] + 4 * i) for i in range(nwords)]
        linked = [word(place + 4 * i) for i in range(nwords)]
        f.write(f"{kind} {place:#x} {tgt:#x} {nwords} " + " ".join(f"{w:#010x}" for w in zero + linked) + "\n")
print("vectors written")
