# SPDX-License-Identifier: Apache-2.0
"""Execute the exact packed words on Apple Silicon against a lane-wise reference."""
import ctypes
import math
from pathlib import Path
import random
import re
import struct
import subprocess
import tempfile
from packed import assemble, sequences


def ints(data, width, signed=False):
    return [int.from_bytes(data[i:i+width], "little", signed=signed)
            for i in range(0, len(data), width)]


def pack(values, width):
    return b"".join((n % (1 << (8*width))).to_bytes(width, "little") for n in values)


def expected(name, w, a, b):
    if name.isdigit():
        start = int(name) - 64
        return (b + a + bytes(16))[start:start+16]
    if name == "AND_NOT":
        return bytes(y & ~x for x, y in zip(a, b))
    if name == "PICK":
        return bytes(0 if y & 128 else a[y & 15] for y in b)
    if name == "MAGNITUDE":
        return pack(map(abs, ints(b, w, True)), w)
    if name == "EXTEND":
        return pack(ints(b[:8], w, True), 2*w)
    if name.startswith("PACK_"):
        size = 1 if "WORDS" in name else 2
        limit = 1 << (8*size - int(name.endswith("SIGNED")))
        low = -limit if name.endswith("SIGNED") else 0
        return pack((max(low, min(limit-1, x)) for x in ints(a+b, size*2, True)), size)
    if name.startswith("MULTIPLY_"):
        high = "HIGH" in name
        size, step = (2, 1) if high else (4, 2)
        x, y = [ints(buf, size, name.endswith("SIGNED"))[::step] for buf in (a, b)]
        return pack(((i*j) >> (16 if high else 0) for i, j in zip(x, y)), 2 if high else 8)
    if name == "DISTANCES":
        diff = [abs(x-y) for x, y in zip(a, b)]
        return pack([sum(diff[:8]), sum(diff[8:])], 8)
    if name.startswith(("ALL_", "EACH_")):
        counts = ints(b, w) if name.startswith("EACH") else [ints(b, 8)[0]] * (16//w)
        values = ints(a, w, name.endswith("SIGNED"))
        return pack((x << min(n, 8*w) if name.endswith("LEFT") else x >> min(n, 8*w)
                     for x, n in zip(values, counts)), w)
    if name.startswith("FLOAT_"):
        fmt = "<4f" if w == 4 else "<2d"
        pairs = zip(struct.unpack(fmt, a), struct.unpack(fmt, b))
        op = name[6:]
        compare = {"EQUAL": lambda x,y: x == y, "NOT_EQUAL": lambda x,y: x != y,
                   "LESS": lambda x,y: x < y, "LESS_OR_EQUAL": lambda x,y: x <= y}
        if op in compare:
            return pack((-int(compare[op](x,y)) for x,y in pairs), w)
        calc = {"ADD": lambda x,y: x+y, "SUB": lambda x,y: x-y, "DIVIDE": lambda x,y: x/y,
                "MULTIPLY": lambda x,y: x*y, "MIN": lambda x,y: x if x < y else y,
                "MAX": lambda x,y: x if x > y else y, "ROOT": lambda x,y: math.sqrt(y),
                "TO_ZERO": lambda x,y: math.trunc(y), "UP": lambda x,y: math.ceil(y),
                "DOWN": lambda x,y: math.floor(y)}
        return struct.pack(fmt, *(calc[op](x,y) for x,y in pairs))
    src, dst = name.split("_TO_")
    fmt = {"INTS": "<4i", "SINGLES": "<4f", "DOUBLES": "<2d"}
    values = struct.unpack(fmt[src], b)
    if dst == "INTS":
        return pack((int(x) if -(1<<31) <= x < (1<<31) else -(1<<31) for x in values), 4).ljust(16, b"\0")
    return struct.pack(fmt[dst], *values[:2 if dst == "DOUBLES" else 4],
                       *([0,0] if src == "DOUBLES" else []))


def samples(name, w):
    rng = random.Random(17)
    if name.startswith("FLOAT_"):
        fmt = "<4f" if w == 4 else "<2d"
        yield struct.pack(fmt, *([-2.5, 7.125]*(8//w))), struct.pack(fmt, *([4.0, 2.25]*(8//w)))
        if name.endswith(("MIN","MAX","EQUAL","LESS")):
            yield struct.pack(fmt, *([float("nan"), -0.0]*(8//w))), struct.pack(fmt, *([1.0, 0.0]*(8//w)))
        return
    if "_TO_" in name and not name.startswith("INTS"):
        fmt = "<4f" if name.startswith("SINGLES") else "<2d"
        for vals in ((2.75, -4.25), (2**31, -2**35), (float("nan"), float("inf"))):
            yield bytes(16), struct.pack(fmt, *(vals*(2 if fmt == "<4f" else 1)))
        return
    for n in [0, 1, 7, 15, 32, 63, 64, 256, 65535]:
        yield rng.randbytes(16), pack([n]*(16//(w or 1)), w or 1)
    for _ in range(12):
        yield rng.randbytes(16), rng.randbytes(16)


rows = list(sequences())
words = assemble(rows)
source = [".text"]
for i, (_, _, seq) in enumerate(rows):
    source += [f".globl _test{i}", f"_test{i}:", "ldr q24, [x0]", "ldr q25, [x1]"]
    source.extend(f".long {next(words)}" for _ in seq)
    source += ["str q26, [x2]", "ret"]
with tempfile.TemporaryDirectory() as tmp:
    lib = Path(tmp) / "packed.dylib"
    subprocess.run(["clang", "-dynamiclib", "-arch", "arm64", "-x", "assembler", "-", "-o", lib],
                   input="\n".join(source)+"\n", text=True, check=True)
    native = ctypes.CDLL(str(lib))
    total = 0
    for i, (name, width, _) in enumerate(rows):
        fn = getattr(native, f"test{i}")
        fn.argtypes = [ctypes.c_void_p]*3
        fn.restype = None
        for first, second in samples(name, width):
            result = ctypes.create_string_buffer(16)
            fn(first, second, result)
            want = expected(name, width, first, second)
            if result.raw != want:
                raise SystemExit(f"{name}/{width} got {result.raw.hex()} expected {want.hex()}")
            total += 1
    print(f"Checked {len(rows)} packed sequences in {total} native cases")

# Require a dispatch path for every width admitted by the Quick IR.
# This checks routing, independently of the numeric examples above.
ir = Path(__file__).resolve().parents[3] / "compiler/backend/codegen/quick/ir"
spec = (ir / "specs/Program.antt").read_text()
widths = [int(n) for n in re.search(r"^widths = \[([\d,\s]+)\]", spec, re.M)[1].split(",")]
codes = {int(n): k for k, n in re.findall(r"pub const LANE_(\w+): u8 = (\d+);", (ir / "src/lib.rt").read_text())}
direct = Path(__file__).with_name("neon.rt").read_text()
native = {key: (4 if limit else 8) for key, limit in re.findall(r"LANE_(\w+)( if width < 8)? =>", direct)}
native["SPREAD"] = 8
paths = {(name, width) for name, width, _ in rows}
total = 0
for code, mask in list(enumerate(widths)) + [(i, 15) for i in range(64, 96)]:
    name = codes[code] if code < 64 else str(code)
    for w in (1, 2, 4, 8):
        if mask & w:
            if w > native.get(name, 0) and (name, w) not in paths and (name, 0) not in paths:
                raise SystemExit(f"unhandled Quick packed opcode {name}/{w}")
            total += 1
print(f"Checked dispatch for {total} Quick lane opcode and width combinations")
