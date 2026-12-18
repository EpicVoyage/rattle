"""The objects of app/main.rt, written by P3.7's Python reference writer (tools/arm64-port/P3.7).

usage: python3 -I ref.py OUT_DIR   (writes OUT_DIR/t42.o and OUT_DIR/thello.o)
"""

import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "P3.7"))
from macho_ref import (Code, Contents, Definition, Function, Object, Pointer, Relocation,  # noqa
                       Runtime, Static, foreign_id, link_macho_object)

RETURNS_42 = [0x52800540, 0xd65f03c0]
CALLS_SAY = [0xa9bf7bfd, 0x910003fd, 0x94000000, 0xd1004000, 0x9100a800, 0xa8c17bfd, 0xd65f03c0]
SAY = [0xa9bf7bfd, 0x910003fd, 0xd2800020, 0x90000009, 0xf9400121, 0xd2800202, 0xd2800026,
       0x94000000, 0xa8c17bfd, 0xd65f03c0]
MESSAGE = b"hello from P3.9\n"


def words(ws):
    return b"".join(struct.pack("<I", w) for w in ws)


def start(code):
    return Definition(Runtime("Start"), "start", Contents("Code", code=code))


def returns_42():
    return [Object([start(Code(words(RETURNS_42), []))], [])]


def says_hello():
    say, message, pointer = Function("app::say"), Static("app::MESSAGE"), Static("app::POINTER")
    foreign = Function(foreign_id("rattle_linux_call"))
    main = Code(words(CALLS_SAY), [Relocation(8, "Branch26", say)])
    body = Code(words(SAY), [Relocation(12, "AdrpLdr", pointer), Relocation(28, "Branch26", foreign)])
    return [Object([
        start(main),
        Definition(say, "app::say", Contents("Code", code=body)),
        Definition(message, "app::MESSAGE", Contents("Constant", data=MESSAGE, align=1)),
        Definition(pointer, "app::POINTER",
                   Contents("Variable", data=bytes(8), align=8, pointers=[Pointer(0, message, 0)])),
    ], ["rattle_linux_call"])]


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    for name, objects in (("t42", returns_42()), ("thello", says_hello())):
        data = link_macho_object(objects)
        with open(os.path.join(out, name + ".o"), "wb") as f:
            f.write(data)
        print(f"{name}.o: {len(data)} bytes")
