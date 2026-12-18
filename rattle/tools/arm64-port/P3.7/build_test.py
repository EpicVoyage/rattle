"""Builds the hand-made description and writes t.o with the reference writer.

usage: python3 build_test.py OUT.o
"""

import struct
import sys

from macho_ref import (Code, Contents, Definition, Function, Marker, Object, Pointer, Relocation,
                       Runtime, Shortcut, Static, ThreadLocal, foreign_id, link_macho_object)

# ---- a few A64 encodings (checked against otool -tv after linking)

FP, LR, SP, XZR = 29, 30, 31, 31


def stp_pre(t1, t2, n, imm):  # stp xt1, xt2, [xn, #imm]!
    return 0xA9800000 | (((imm // 8) & 0x7F) << 15) | (t2 << 10) | (n << 5) | t1


def ldp_post(t1, t2, n, imm):  # ldp xt1, xt2, [xn], #imm
    return 0xA8C00000 | (((imm // 8) & 0x7F) << 15) | (t2 << 10) | (n << 5) | t1


def add_imm(d, n, imm=0):
    return 0x91000000 | (imm << 10) | (n << 5) | d


def ldr(t, n, imm=0):  # ldr xt, [xn, #imm]
    return 0xF9400000 | ((imm // 8) << 10) | (n << 5) | t


def str_(t, n, imm=0):
    return 0xF9000000 | ((imm // 8) << 10) | (n << 5) | t


def strb(t, n):
    return 0x39000000 | (n << 5) | t


def ldrb(t, n):
    return 0x39400000 | (n << 5) | t


def adrp(d):
    return 0x90000000 | d


def bl():
    return 0x94000000


def b():
    return 0x14000000


def b_ne():
    return 0x54000001


def blr(n):
    return 0xD63F0000 | (n << 5)


def ret():
    return 0xD65F03C0


def movz(d, imm, shift=0):
    return 0xD2800000 | ((shift // 16) << 21) | (imm << 5) | d


def movk(d, imm, shift=0):
    return 0xF2800000 | ((shift // 16) << 21) | (imm << 5) | d


def mov_w(d, imm):  # movz wd, #imm
    return 0x52800000 | (imm << 5) | d


def mov_x(d, m):  # orr xd, xzr, xm
    return 0xAA0003E0 | (m << 16) | d


def add_reg(d, n, m):
    return 0x8B000000 | (m << 16) | (n << 5) | d


def sub_reg(d, n, m):
    return 0xCB000000 | (m << 16) | (n << 5) | d


def cmp_reg(n, m):
    return 0xEB00001F | (m << 16) | (n << 5)


class Asm:
    def __init__(self):
        self.words = []
        self.relocations = []

    def __call__(self, *words):
        self.words.extend(words)

    def here(self):
        return 4 * len(self.words)

    def refer(self, field, target, *words):
        self.relocations.append(Relocation(self.here(), field, target))
        self.words.extend(words)

    def address(self, register, target, field="AdrpAdd"):
        second = add_imm(register, register) if field == "AdrpAdd" else ldr(register, register)
        self.refer(field, target, adrp(register), second)

    def check(self, code, n, m):
        """Exits with `code` unless xn == xm."""
        self(mov_w(0, code), cmp_reg(n, m))
        self.refer("Cond19", FAIL, b_ne())

    def code(self):
        return Code(b"".join(struct.pack("<I", w) for w in self.words), self.relocations)


def code_item(symbol, name, asm):
    return Definition(symbol, name, Contents("Code", code=asm.code()))


PRINTF = Function(foreign_id("printf"))
PUTS = Function(foreign_id("puts"))
EXIT = Function(foreign_id("exit"))

MAIN = Runtime("Start")
GREET = Function("a::greet")
GREET2 = Function("a::greet2")
FAIL = Function("a::fail")
MSG = Static("a::MSG")
MSG2 = Static("a::MSG2")
MSG3 = Static("a::MSG3")
TABLE = Static("a::TABLE")
BIG = Static("b::BIG")
CACHE = Shortcut("b::f")
LOCAL = ThreadLocal("b::LOCAL")
EMPTY = Static("b::EMPTY")
BIG_BYTES = 256 << 20


def main_code():
    a = Asm()
    a(stp_pre(FP, LR, SP, -32), add_imm(FP, SP), str_(19, SP, 16))
    a.refer("Branch26", GREET, bl())
    # A pointer in __data to a function, called.
    a.address(19, TABLE)
    a(ldr(8, 19, 0), blr(8))
    # A pointer to a string with an addend, and one to a foreign function.
    a(ldr(0, 19, 8), ldr(9, 19, 16), blr(9))
    # 256 MiB of zeros: the first and the last byte.
    a.address(9, BIG)
    a(mov_w(10, 7), strb(10, 9), ldrb(12, 9))
    a.check(1, 12, 10)
    a(movz(11, 0x0FFF, 16), movk(11, 0xFFFF, 0), add_reg(9, 9, 11))
    a(mov_w(10, 9), strb(10, 9), ldrb(12, 9))
    a.check(2, 12, 10)
    # The markers: LocalsAlign - LoadAddress is the alignment of the thread locals, a page.
    a(movz(3, 0x4000))
    a.address(1, Marker("LocalsAlign"))
    a.address(2, Marker("LoadAddress"))
    a(sub_reg(1, 1, 2))
    a.check(3, 1, 3)
    a.refer("MovWide", Marker("LocalsAlign"), movz(4, 0), movk(4, 0, 16), movk(4, 0, 32), movk(4, 0, 48))
    a.check(4, 4, 3)
    a.address(5, Marker("LocalsEnd"))
    a.address(6, Marker("LocalsStart"))
    a(sub_reg(5, 5, 6))
    a.check(5, 5, 3)
    a.address(7, LOCAL)
    a.address(6, Marker("FirstLocal"))
    a.check(6, 7, 6)
    # The tables' zeros are writable.
    a.address(8, CACHE)
    a(str_(3, 8, 8), ldr(9, 8, 8))
    a.check(7, 9, 3)
    # A foreign function's address, from an AdrpAdd, is the one the pointer in __data holds.
    a.address(8, PUTS)
    a(ldr(9, 19, 16))
    a.check(8, 8, 9)
    # An AdrpLdr loads or stores the item's contents, with the offset scaled by the access size.
    a.refer("AdrpLdr", TABLE, adrp(8), ldr(8, 8))
    a(ldr(9, 19, 0))
    a.check(9, 8, 9)
    a.refer("AdrpLdr", MSG2, adrp(8), ldrb(8, 8))
    a(movz(9, ord("X")))
    a.check(11, 8, 9)
    a(movz(10, 0x1234))
    a.refer("AdrpLdr", CACHE, adrp(8), str_(10, 8))
    a.address(9, CACHE)
    a(ldr(9, 9, 0))
    a.check(12, 9, 10)
    # An empty item at the end of __data.
    a.address(8, EMPTY)
    a.address(9, TABLE)
    a(movz(10, 32), add_reg(9, 9, 10))
    a.check(10, 8, 9)
    a(mov_w(0, 0), ldr(19, SP, 16), ldp_post(FP, LR, SP, 32), ret())
    return a


def greet_code():
    a = Asm()
    a(stp_pre(FP, LR, SP, -16), add_imm(FP, SP))
    a.address(0, MSG)
    a.address(16, PRINTF)
    a(blr(16), ldp_post(FP, LR, SP, 16), ret())
    return a


def greet2_code():
    a = Asm()
    a(stp_pre(FP, LR, SP, -16), add_imm(FP, SP))
    a.address(0, MSG3)
    a.refer("Branch26", PUTS, bl())
    a(ldp_post(FP, LR, SP, 16), ret())
    return a


def fail_code():
    a = Asm()
    a.refer("Branch26", EXIT, b())
    return a


def objects():
    a = Object([
        code_item(MAIN, "a::main", main_code()),
        code_item(GREET, "a::greet", greet_code()),
        code_item(GREET2, "a::greet2", greet2_code()),
        code_item(FAIL, "a::fail", fail_code()),
        Definition(MSG, "a::MSG", Contents("Constant", data=b"hello from a Rattle MH_OBJECT\n\0", align=1)),
        Definition(MSG2, "a::MSG2", Contents("Constant", data=b"XXX:pointer with an addend\0", align=1)),
        Definition(MSG3, "a::MSG3", Contents("Constant", data=b"called through a pointer in __data\0", align=1)),
        Definition(TABLE, "a::TABLE", Contents("Variable", data=bytes(24), align=8, pointers=[
            Pointer(0, GREET2), Pointer(8, MSG2, 4), Pointer(16, PUTS)])),
    ], ["printf", "puts", "exit"], [BIG, CACHE, LOCAL, EMPTY])
    b = Object([
        Definition(BIG, "b::BIG", Contents("Zeroed", size=BIG_BYTES, align=16)),
        Definition(CACHE, "b::f", Contents("Cache", size=64, align=8)),
        Definition(LOCAL, "b::LOCAL", Contents("ThreadLocal", size=64, align=8)),
        Definition(EMPTY, "b::EMPTY", Contents("Variable", data=b"", align=1)),
    ], [])
    return [a, b]


if __name__ == "__main__":
    data = link_macho_object(objects())
    with open(sys.argv[1], "wb") as f:
        f.write(data)
    print(f"wrote {len(data)} bytes to {sys.argv[1]}")
