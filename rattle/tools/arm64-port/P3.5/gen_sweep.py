# Assembler oracle: writes sweep.s with instructions whose immediates clang computes from numbers
# (b #d, b.ne #d, adrp x0, #pages*4096, add #lo12, ldr [x, #off], movz/movk), each with a twin whose
# immediates are 0. Then assembles it and writes sweep.vectors in the format of linked.vectors, with
# a synthetic place and target that give those immediates.
import random
import struct
import subprocess
import sys

random.seed(5335)
M = 1 << 64
lines, zlines, vec = [], [], []
n = 0


def site(kind, place, target, real, zero):
    global n
    lines.append(f"_r{n}:")
    lines.extend("    " + r for r in real)
    zlines.append(f"_q{n}:")
    zlines.extend("    " + z for z in zero)
    vec.append((f"_r{n}", f"_q{n}", kind, place % M, target % M, len(real)))
    n += 1


def rplace():
    return random.choice([0, 4, 0xFFC, 0x1000, M - 4, M - 0x1000, 1 << 63]) if random.random() < 0.2 \
        else random.randrange(0, M) & ~3


R = list(range(31))
conds = ["eq", "ne", "hs", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le", "al", "nv"]

# Branch26
edges26 = [-(1 << 27), (1 << 27) - 4, 0, 4, -4, 1 << 26, -(1 << 26)]
for i in range(400):
    d = edges26[i] if i < len(edges26) else random.randrange(-(1 << 25), 1 << 25) * 4
    op = random.choice(["b", "bl"])
    p = rplace()
    site("Branch26", p, p + d, [f"{op} #{d}"], [f"{op} #0"])

# Cond19
edges19 = [-(1 << 20), (1 << 20) - 4, 0, 4, -4]
for i in range(600):
    d = edges19[i % 5] if i < 40 else random.randrange(-(1 << 18), 1 << 18) * 4
    k = random.randrange(9)
    r = random.choice(R)
    if k == 0:
        c = random.choice(conds)
        real, zero = f"b.{c} #{d}", f"b.{c} #0"
    elif k == 1:
        real, zero = f"cbz x{r}, #{d}", f"cbz x{r}, #0"
    elif k == 2:
        real, zero = f"cbnz w{r}, #{d}", f"cbnz w{r}, #0"
    elif k == 3:
        real, zero = f"ldr x{r}, #{d}", f"ldr x{r}, #0"
    elif k == 4:
        real, zero = f"ldr w{r}, #{d}", f"ldr w{r}, #0"
    elif k == 5:
        real, zero = f"ldrsw x{r}, #{d}", f"ldrsw x{r}, #0"
    elif k == 6:
        real, zero = f"ldr q{r}, #{d}", f"ldr q{r}, #0"
    elif k == 7:
        real, zero = f"ldr d{r}, #{d}", f"ldr d{r}, #0"
    else:
        real, zero = f"b.{random.choice(conds)} #{d}", None
        zero = real.split(" #")[0] + " #0"
    p = rplace()
    site("Cond19", p, p + d, [real], [zero])

# AdrpAdd: adrp with a page distance, then add of the offset in the page.
edges21 = [-(1 << 20), (1 << 20) - 1, 0, 1, -1]
for i in range(600):
    k = edges21[i] if i < len(edges21) else random.randrange(-(1 << 20), 1 << 20)
    lo = random.choice([0, 4095, random.randrange(4096)])
    r, s, t = random.choice(R), random.choice(R), random.choice(R)
    p = rplace() | random.randrange(4096) & ~3
    target = (p // 4096 + k) * 4096 + lo
    sf = random.choice(["x", "w"]) if False else "x"
    site("AdrpAdd", p, target,
         [f"adrp x{r}, #{k * 4096}", f"add x{s}, x{t}, #{lo}"],
         [f"adrp x{r}, #0", f"add x{s}, x{t}, #0"])

# AdrpLdr of every size.
mem = [("ldrb w{d}", 1), ("ldrsb w{d}", 1), ("ldrsb x{d}", 1), ("strb w{d}", 1), ("ldr b{d}", 1),
       ("str b{d}", 1), ("ldrh w{d}", 2), ("ldrsh x{d}", 2), ("strh w{d}", 2), ("ldr h{d}", 2),
       ("ldr w{d}", 4), ("ldrsw x{d}", 4), ("str w{d}", 4), ("ldr s{d}", 4), ("str s{d}", 4),
       ("ldr x{d}", 8), ("str x{d}", 8), ("ldr d{d}", 8), ("str d{d}", 8), ("prfm pldl1keep", 8),
       ("ldr q{d}", 16), ("str q{d}", 16)]
for i in range(800):
    op, size = mem[i % len(mem)]
    k = random.randrange(-(1 << 20), 1 << 20)
    j = random.choice([0, 4096 // size - 1, random.randrange(4096 // size)])
    r, d = random.choice(R), random.choice(R)
    p = rplace()
    target = (p // 4096 + k) * 4096 + j * size
    o = op.format(d=d)
    site("AdrpLdr", p, target,
         [f"adrp x{r}, #{k * 4096}", f"{o}, [x{r}, #{j * size}]"],
         [f"adrp x{r}, #0", f"{o}, [x{r}, #0]"])

# MovWide
for i in range(300):
    v = random.choice([0, M - 1, 0x1234, 1 << 63, random.randrange(M), random.randrange(1 << 20)])
    r = random.choice(R)
    parts = [(v >> (16 * k)) & 0xFFFF for k in range(4)]
    site("MovWide", rplace(), v,
         [f"movz x{r}, #{parts[0]}"] + [f"movk x{r}, #{parts[k]}, lsl #{16 * k}" for k in (1, 2, 3)],
         [f"movz x{r}, #0"] + [f"movk x{r}, #0, lsl #{16 * k}" for k in (1, 2, 3)])

with open("sweep.s", "w") as f:
    f.write(".text\n.p2align 2\n" + "\n".join(lines) + "\n")
    f.write(".section __TEXT,__zeros,regular,pure_instructions\n.p2align 2\n" + "\n".join(zlines) + "\n")
subprocess.run(["clang", "-arch", "arm64", "-c", "sweep.s", "-o", "sweep.o"], check=True)

data = open("sweep.o", "rb").read()
ncmds = struct.unpack_from("<I", data, 16)[0]
at, sections = 32, []
for _ in range(ncmds):
    cmd, size = struct.unpack_from("<II", data, at)
    if cmd == 0x19:
        nsects = struct.unpack_from("<I", data, at + 64)[0]
        for s in range(nsects):
            addr, sz, off = struct.unpack_from("<QQI", data, at + 72 + 80 * s + 32)
            sections.append((addr, sz, off))
    at += size


def word(address):
    for addr, sz, off in sections:
        if addr <= address < addr + sz:
            return struct.unpack_from("<I", data, off + address - addr)[0]
    raise KeyError(hex(address))


relocs = subprocess.run(["otool", "-r", "sweep.o"], capture_output=True, text=True).stdout
assert "entries" not in relocs, "the sweep must have no relocations:\n" + relocs[:400]
symbols = {}
for line in subprocess.run(["nm", "sweep.o"], capture_output=True, text=True, check=True).stdout.split("\n"):
    parts = line.split()
    if len(parts) == 3:
        symbols[parts[2]] = int(parts[0], 16)
with open("sweep.vectors", "w") as f:
    for real, zero, kind, place, target, count in vec:
        z = [word(symbols[zero] + 4 * i) for i in range(count)]
        w = [word(symbols[real] + 4 * i) for i in range(count)]
        f.write(f"{kind} {place:#x} {target:#x} {count} " + " ".join(f"{x:#010x}" for x in z + w) + "\n")
print(len(vec), "sweep vectors")
