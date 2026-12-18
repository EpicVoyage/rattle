# Writes linked.s and linked.manifest: sites with relocations that clang and ld resolve, each with
# its zero-immediate twin in __TEXT,__zeros (or __DATA,__dzeros), so the test can apply ref.c's fill
# to the twin and compare with what ld wrote.
import random
import sys

random.seed(35)
out = []
zeros = []
dzeros = []
data_sites = []
manifest = []  # (site symbol, kind, target symbol, addend, zero symbol, words)

n = 0


def site(kind, target, addend, real, zero):
    global n
    name = f"_s{n}"
    zname = f"_z{n}"
    n += 1
    out.append(f"{name}:")
    out.extend("    " + r for r in real)
    zeros.append(f"{zname}:")
    zeros.extend("    " + z for z in zero)
    manifest.append((name, kind, target, addend, zname, len(real)))


def sym(target, addend):
    if addend == 0:
        return target
    return f"{target}{addend:+d}"


regs = list(range(0, 16)) + [19, 20, 21, 27, 28, 29, 30]

# Branch26: b and bl to code in far segments, both directions, and to _main.
for target in ["_hi_code", "_lo_code", "_main", "_hi_code_end"]:
    for addend in [0, 4, 64, 4096] if target != "_main" else [0, 8]:
        for op in ["b", "bl"]:
            site("Branch26", target, addend, [f"{op} {sym(target, addend)}"], [f"{op} #0"])

# AdrpAdd to data and code everywhere, with many registers and addends.
targets = [("_hi_data", 1), ("_lo_data", 1), ("_near_data", 1), ("_hi_code", 4), ("_lo_code", 4)]
for target, _ in targets:
    for _ in range(6):
        r, s = random.choice(regs), random.choice(regs)
        addend = random.choice([0, 1, 7, 4095, 4096, 4097, 12345, 100])
        if target.endswith("code"):
            addend = abs(addend) // 4 * 4
        e = sym(target, addend)
        site("AdrpAdd", target, addend,
             [f"adrp x{r}, {e}@PAGE", f"add x{s}, x{r}, {e}@PAGEOFF"],
             [f"adrp x{r}, #0", f"add x{s}, x{r}, #0"])

# AdrpLdr: loads and stores of every size, aligned to their size.
loads = [
    ("ldrb w{d}", 1), ("ldrsb x{d}", 1), ("strb w{d}", 1), ("ldr b{d}", 1),
    ("ldrh w{d}", 2), ("ldrsh w{d}", 2), ("strh w{d}", 2), ("ldr h{d}", 2),
    ("ldr w{d}", 4), ("ldrsw x{d}", 4), ("str w{d}", 4), ("ldr s{d}", 4),
    ("ldr x{d}", 8), ("str x{d}", 8), ("ldr d{d}", 8), ("str d{d}", 8),
    ("ldr q{d}", 16), ("str q{d}", 16),
]
for target in ["_hi_data", "_lo_data", "_near_data"]:
    for op, size in loads:
        for _ in range(2):
            r = random.choice([x for x in regs if x != 30])
            d = random.choice(regs[:16])
            addend = random.randrange(0, 8192 // size) * size
            e = sym(target, addend)
            o = op.format(d=d)
            site("AdrpLdr", target, addend,
                 [f"adrp x{r}, {e}@PAGE", f"{o}, [x{r}, {e}@PAGEOFF]"],
                 [f"adrp x{r}, #0", f"{o}, [x{r}, #0]"])

# Cond19 and Branch26 to local labels within __text, which the assembler resolves itself, up to
# almost 1 MiB either way.
conds = ["b.eq", "b.ne", "b.hs", "b.lo", "b.mi", "b.vs", "b.hi", "b.ge", "b.lt", "b.gt", "b.le",
         "b.al"]
local_sites = []
for i in range(24):
    kind = random.choice(["cond", "cbz", "cbnz", "ldrlit", "ldrlitw", "b"])
    local_sites.append(kind)


def local(kind, label):
    r = random.choice(regs[:16])
    if kind == "cond":
        c = random.choice(conds)
        return "Cond19", [f"{c} {label}"], [f"{c} #0"]
    if kind == "cbz":
        return "Cond19", [f"cbz x{r}, {label}"], [f"cbz x{r}, #0"]
    if kind == "cbnz":
        return "Cond19", [f"cbnz w{r}, {label}"], [f"cbnz w{r}, #0"]
    if kind == "ldrlit":
        return "Cond19", [f"ldr x{r}, {label}"], [f"ldr x{r}, #0"]
    if kind == "ldrlitw":
        return "Cond19", [f"ldr w{r}, {label}"], [f"ldr w{r}, #0"]
    return "Branch26", [f"b {label}"], [f"b #0"]


text_header = [".section __TEXT,__text,regular,pure_instructions", ".globl _main", ".p2align 2",
               "_main:", "    mov w0, #0", "    ret"]

# backwards local targets first, then a gap, then sites, then a gap, then forwards targets
pre = ["    nop", "Lback0:", "_back0:", "    nop"]
gap = 0xFF000  # with the sites in between, just under 1 MiB from each label to the farthest site
for kind in local_sites[:12]:
    k, real, zero = local(kind, "Lback0")
    site(k, "_back0", 0, real, zero)
for kind in local_sites[12:]:
    k, real, zero = local(kind, "Lfwd0")
    site(k, "_fwd0", 0, real, zero)

with open("linked.s", "w") as f:
    f.write("\n".join(text_header) + "\n")
    f.write("\n".join(pre) + "\n")
    f.write(f"    .space {gap}\n")
    f.write("\n".join(out) + "\n")
    f.write(f"    .space {gap - 64}\n")
    f.write("Lfwd0:\n_fwd0:\n    nop\n    ret\n")
    f.write("\n.section __TEXT,__zeros,regular,pure_instructions\n.p2align 2\n")
    f.write("\n".join(zeros) + "\n")
    # far code
    f.write("\n.section __FARHI,__code,regular,pure_instructions\n.globl _hi_code\n.p2align 4\n")
    f.write("_hi_code:\n    mov w0, #7\n    ret\n    .space 4096\n.globl _hi_code_end\n_hi_code_end:\n    ret\n")
    f.write("\n.section __FARLO,__code,regular,pure_instructions\n.globl _lo_code\n.p2align 4\n")
    f.write("    .space 256\n_lo_code:\n    mov w0, #9\n    ret\n    .space 4096\n")
    for seg, name in [("__DHI", "_hi_data"), ("__DLO", "_lo_data"), ("__DATA", "_near_data")]:
        f.write(f"\n.section {seg},__data\n.globl {name}\n.p2align 4\n")
        f.write(f"    .space 4096\n{name}:\n    .space 16384\n")
    # Abs64 sites
    f.write("\n.section __DATA,__ptrs\n.p2align 3\n")
    for i, (t, a) in enumerate([("_hi_data", 0), ("_lo_data", 24), ("_near_data", -8),
                                ("_hi_code", 0), ("_main", 0), ("_lo_code", 4)]):
        f.write(f"_p{i}:\n    .quad {sym(t, a)}\n")
        manifest.append((f"_p{i}", "Abs64", t, a, None, 2))

with open("linked.manifest", "w") as f:
    for m in manifest:
        f.write(" ".join(str(x) for x in m) + "\n")
print(len(manifest), "sites")
