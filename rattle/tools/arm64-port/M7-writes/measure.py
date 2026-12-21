# SPDX-License-Identifier: Apache-2.0
"""Read-only count of candidate ARM64 slot patterns, without rewriting the binary."""
from pathlib import Path
import struct
import sys


def section(data):
    magic, cpu, _, _, commands = struct.unpack_from("<5I", data)
    if (magic, cpu) != (0xFEEDFACF, 0x0100000C):
        raise ValueError("expected a thin arm64 Mach-O")
    pos = 32
    for _ in range(commands):
        cmd, size = struct.unpack_from("<II", data, pos)
        if cmd == 0x19:
            count, = struct.unpack_from("<I", data, pos + 64)
            for i in range(count):
                name, segment, _, length, start = struct.unpack_from(
                    "<16s16sQQI", data, pos + 72 + i * 80)
                if (segment.rstrip(b"\0"), name.rstrip(b"\0")) == (b"__TEXT", b"__text"):
                    if start + length > len(data) or length % 4:
                        raise ValueError("invalid section")
                    return memoryview(data)[start:start + length]
        pos += size
    raise ValueError("missing __TEXT,__text")


def measure(code):
    cond = padded = far = address = 0
    distant = []
    previous = 0
    for index, (word,) in enumerate(struct.iter_unpack("<I", code)):
        if previous & 0xff000010 == 0x54000000:
            cond += 1
            padded += word == 0xd503201f
            if previous & 0xfffffff0 == 0x54000040 and word >> 26 == 5:
                far += 1
                # B is the second word, so add one to its signed displacement.
                delta = ((word & 0x3ffffff) ^ 0x2000000) - 0x2000000 + 1
                if (previous & 15) < 14 and not -(1 << 18) <= delta < (1 << 18):
                    distant.append((4 * (index - 1), 4 * (index - 1 + delta)))
        if previous & 0x9f000000 == 0x10000000 and word == 0xd503201f:
            address += 1
        previous = word
    cond += previous & 0xff000010 == 0x54000000
    print(f"__text {len(code)} bytes, B.cond {cond}, B.cond/NOP {padded}, "
          f"B.cond +8/B {far}, ADR/NOP {address}")
    print(f"Beyond conditional range {len(distant)}, distinct destinations "
          f"{len(set(dst for _, dst in distant))}")
    # Model the second instruction of a prior long jump as a shared gateway.
    # Only count aligned, ordinary conditional sites and in-section destinations.
    recent = {}
    reused = 0
    for pc, dst in distant:
        if not 0 <= dst < len(code):
            continue
        gateway = recent.get(dst)
        if gateway is not None and pc - gateway <= 1048576:
            reused += 1
        else:
            recent[dst] = pc + 4
    print(f"Previous gateway candidates {reused}, potential reduction {4*reused} bytes")
    savings = 4 * (padded + address)
    print(f"Candidate padding {savings} bytes ({100*savings/max(1,len(code)):.2f}% of __text)")


if __name__ == "__main__":
    measure(section(Path(sys.argv[1]).read_bytes()))
