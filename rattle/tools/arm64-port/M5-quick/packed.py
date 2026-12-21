# SPDX-License-Identifier: Apache-2.0
"""Assemble fixed NEON sequences for Quick's less common packed operations."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "M7-writes"))
from measure import section


def sequences():
    # v24 and v25 snapshot the x86 first and second operands. Return v26.
    # All four scratch vectors and x16 are outside Quick's allocation set.
    yield "AND_NOT", 0, ["bic v26.16b, v25.16b, v24.16b"]
    yield "PICK", 0, ["movi v27.16b, #143", "and v27.16b, v25.16b, v27.16b",
                      "tbl v26.16b, {v24.16b}, v27.16b"]
    for w, lanes, long in [(1, "16b", "8h"), (2, "8h", "4s"), (4, "4s", "2d")]:
        yield "MAGNITUDE", w, [f"abs v26.{lanes}, v25.{lanes}"]
        yield "EXTEND", w, [f"sxtl v26.{long}, v25.{8//w}{lanes[-1]}"]
    for kind, op in [("", "sqxtun"), ("_SIGNED", "sqxtn")]:
        for name, low, wide in [("WORDS", "8b", "8h"), ("DOUBLES", "4h", "4s")]:
            yield "PACK_" + name + kind, 0, [f"{op} v26.{low}, v24.{wide}",
                f"{op}2 v26.{int(low[0])*2}{low[1]}, v25.{wide}"]
    for suffix, op in [("", "umull"), ("_SIGNED", "smull")]:
        yield "MULTIPLY_LONG"+suffix, 0, ["uzp1 v24.4s, v24.4s, v24.4s",
            "uzp1 v25.4s, v25.4s, v25.4s", f"{op} v26.2d, v24.2s, v25.2s"]
        yield "MULTIPLY_HIGH"+suffix, 0, [f"{op} v26.4s, v24.4h, v25.4h",
            f"{op}2 v27.4s, v24.8h, v25.8h", "uzp2 v26.8h, v26.8h, v27.8h"]
    yield "DISTANCES", 0, ["uabd v26.16b, v24.16b, v25.16b", "uaddlp v26.8h, v26.16b",
                           "uaddlp v26.4s, v26.8h", "uaddlp v26.2d, v26.4s"]
    for w, lanes in [(2, "8h"), (4, "4s"), (8, "2d")]:
        for mode in ("ALL", "EACH"):
            if mode == "EACH" and w == 2:
                continue
            for direction in ("LEFT", "RIGHT", "RIGHT_SIGNED"):
                if w == 8 and direction == "RIGHT_SIGNED":
                    continue
                # NEON reads only the low byte of a shift count. Clamp full
                # unsigned counts before narrowing to prevent wraparound.
                seq = [f"mov x16, #{8*w}"]
                if mode == "ALL":
                    seq += ["dup v26.2d, x16", "cmhi v27.2d, v26.2d, v25.2d",
                            "bsl v27.16b, v25.16b, v26.16b", f"dup v27.{lanes}, v27.{lanes[-1]}[0]"]
                else:
                    seq += [f"dup v26.{lanes}, {'x' if w == 8 else 'w'}16",
                            f"cmhi v27.{lanes}, v26.{lanes}, v25.{lanes}",
                            "bsl v27.16b, v25.16b, v26.16b"]
                if direction != "LEFT":
                    seq.append(f"neg v27.{lanes}, v27.{lanes}")
                op = "sshl" if direction == "RIGHT_SIGNED" else "ushl"
                yield mode+"_"+direction, w, seq + [f"{op} v26.{lanes}, v24.{lanes}, v27.{lanes}"]
    for w, lanes in [(4, "4s"), (8, "2d")]:
        a, b, out = [f"v{n}.{lanes}" for n in (24, 25, 26)]
        for name, op in [("ADD","fadd"), ("SUB","fsub"), ("MULTIPLY","fmul"),
                         ("DIVIDE","fdiv"), ("EQUAL","fcmeq")]:
            yield "FLOAT_"+name, w, [f"{op} {out}, {a}, {b}"]
        for name, op in [("LESS","fcmgt"), ("LESS_OR_EQUAL","fcmge")]:
            yield "FLOAT_"+name, w, [f"{op} {out}, {b}, {a}"]
        yield "FLOAT_NOT_EQUAL", w, [f"fcmeq {out}, {a}, {b}", "not v26.16b, v26.16b"]
        # MIN/MAX select the second operand on ties (including +/-0) or NaNs.
        for name, left, right in [("MIN", b, a), ("MAX", a, b)]:
            yield "FLOAT_"+name, w, [f"fcmgt {out}, {left}, {right}", "bsl v26.16b, v24.16b, v25.16b"]
        for name, op in [("ROOT","fsqrt"), ("TO_ZERO","frintz"), ("DOWN","frintm"), ("UP","frintp")]:
            yield "FLOAT_"+name, w, [f"{op} {out}, {b}"]
    yield "INTS_TO_SINGLES", 0, ["scvtf v26.4s, v25.4s"]
    yield "SINGLES_TO_DOUBLES", 0, ["fcvtl v26.2d, v25.2s"]
    yield "DOUBLES_TO_SINGLES", 0, ["fcvtn v26.2s, v25.2d"]
    yield "INTS_TO_DOUBLES", 0, ["sxtl v26.2d, v25.2s", "scvtf v26.2d, v26.2d"]
    for name, lanes in [("SINGLES", "4s"), ("DOUBLES", "2d")]:
        # CVTT returns INT_MIN for NaN and either overflow direction.
        seq = ["mov x16, #0x80000000", f"dup v26.{lanes}, {'x' if lanes == '2d' else 'w'}16",
               f"ucvtf v27.{lanes}, v26.{lanes}", f"fcmgt v27.{lanes}, v27.{lanes}, v25.{lanes}",
               f"fcvtzs v24.{lanes}, v25.{lanes}", "bit v26.16b, v24.16b, v27.16b"]
        if lanes == "2d":
            seq.insert(-1, "movi v26.4s, #128, lsl #24")
            seq += ["sqxtn v26.2s, v26.2d"]
        yield name+"_TO_INTS", 0, seq
    for skip in range(32):
        seq = [] if skip < 16 else ["movi v25.16b, #0"]
        pair = "v25.16b, v24.16b" if skip < 16 else "v24.16b, v25.16b"
        yield str(64+skip), 0, seq + [f"ext v26.16b, {pair}, #{skip%16}"]


def assemble(rows):
    ops = [op for _, _, seq in rows for op in seq]
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / "packed.o"
        subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-c", "-", "-o", obj],
                       input=".text\n" + "\n".join(ops) + "\n", text=True, check=True)
        code = section(obj.read_bytes())
    if len(code) != 4 * len(ops):
        raise ValueError("unexpected packed instruction count")
    return iter(struct.unpack(f"<{len(ops)}I", code))


def generate():
    rows = list(sequences())
    words = assemble(rows)
    arms = []
    for name, width, seq in rows:
        pattern = name if name.isdigit() else "LANE_" + name
        if width:
            pattern += f" if width == {width}"
        lines = [f"                self.native.quick_packed_word(0x{next(words):08X});" for _ in seq]
        arms.append("            " + pattern + " => {\n" + "\n".join(lines) + "\n            }")
    return """
impl Encoder {
    fn packed_lanes(&mut self, code: u8, width: u8, to: u8, from: u8) {
        self.native.quick_packed_inputs(fp_reg(to), fp_reg(from));
        match code {
""" + ",\n".join(arms) + """,
            _ => {
                self.decline("unsupported packed operands");
                return;
            }
        }
        self.native.quick_packed_output(fp_reg(to));
    }
}
"""
