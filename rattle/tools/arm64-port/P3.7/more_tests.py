"""Error cases and variants of the reference writer.

usage: python3 more_tests.py DIR   (writes DIR/fail.o and DIR/far.o for run.sh to link and run)
"""

import sys

import build_test as t
from macho_ref import (Code, Contents, Definition, Function, LinkError, Object, Relocation,
                       Static, ThreadLocal, foreign_id, link_macho_object)


def expect_error(label, objects, wanted):
    try:
        link_macho_object(objects)
    except LinkError as error:
        ok = str(error).startswith(wanted)
        print(f"{'PASS' if ok else 'FAIL'} {label}: {error}")
        return ok
    print(f"FAIL {label}: no error, wanted {wanted}")
    return False


def with_items(extra_a=(), extra_b=(), replace=None):
    objects = t.objects()
    a, b = objects
    if replace:
        a.definitions = [replace.get(d.name, d) for d in a.definitions]
    a.definitions += list(extra_a)
    b.definitions += list(extra_b)
    return objects


def code(field, target, words):
    asm = t.Asm()
    asm.refer(field, target, *words)
    asm(t.ret())
    return asm


results = []

# A b.cond can't reach a foreign function.
results.append(expect_error("Cond19 to a foreign function", with_items(extra_a=[
    t.code_item(Function("a::x"), "a::x", code("Cond19", t.EXIT, [t.b_ne()]))]), "TooFar"))

# A MovWide can only hold a marker's constant.
results.append(expect_error("MovWide to an item", with_items(extra_a=[
    t.code_item(Function("a::x"), "a::x", code("MovWide", t.MSG, [t.movz(0, 0)] + [t.movk(0, 0, s) for s in (16, 32, 48)]))]),
    "Malformed"))

# Abs64 in code would need a text relocation.
results.append(expect_error("Abs64 to an item", with_items(extra_a=[
    t.code_item(Function("a::x"), "a::x", code("Abs64", t.MSG, [0, 0]))]), "Malformed"))

# An AdrpLdr can't load a foreign item's contents.
results.append(expect_error("AdrpLdr to a foreign item", with_items(extra_a=[
    t.code_item(Function("a::x"), "a::x", code("AdrpLdr", t.PUTS, [t.adrp(0), t.ldr(0, 0)]))]), "Malformed"))

# An x86 field.
results.append(expect_error("x86 Near field", with_items(extra_a=[
    t.code_item(Function("a::x"), "a::x", code("Near", t.MSG, [0]))]), "Malformed"))

# More alignment than a page.
results.append(expect_error("alignment over a page", with_items(extra_b=[
    Definition(Static("b::A"), "b::A", Contents("Variable", data=bytes(8), align=32768))]),
    "BadAlignment"))
results.append(expect_error("thread local aligned over a page", with_items(extra_b=[
    Definition(ThreadLocal("b::T"), "b::T", Contents("ThreadLocal", size=8, align=1 << 16))]),
    "BadAlignment"))

# No start.
objects = t.objects()
objects[0].definitions = objects[0].definitions[1:]
results.append(expect_error("no start", objects, "NoStart"))

# A target that nothing defines.
results.append(expect_error("unknown target", with_items(extra_a=[
    t.code_item(Function("a::x"), "a::x", code("Branch26", Function("a::missing"), [t.bl()]))]),
    "UnknownTarget"))

# A foreign function that isn't imported.
results.append(expect_error("foreign function not imported", with_items(extra_a=[
    t.code_item(Function("a::x"), "a::x", code("Branch26", Function(foreign_id("abort")), [t.bl()]))]),
    "UnknownTarget"))

# A bl past 128 MiB of code.
far = 129 << 20
padding = Definition(Function("a::padding"), "a::padding", Contents("Code", code=Code(bytes(far), [])))
caller = t.code_item(Function("a::caller"), "a::caller", code("Branch26", t.GREET, [t.bl()]))
objects = t.objects()
objects[0].definitions = [caller, padding] + objects[0].definitions
results.append(expect_error("bl beyond 128 MiB", objects, "TooFar"))

# An item of another object that isn't imported.
objects = t.objects()
objects[0].imports.remove(t.EMPTY)
results.append(expect_error("another object's item, not imported", objects, "UnknownTarget"))

# An import that nothing defines.
objects = t.objects()
objects[0].imports.append(Static("c::GONE"))
results.append(expect_error("import of a missing item", objects, "Undefined"))

# A duplicate.
results.append(expect_error("duplicate", with_items(extra_a=[
    Definition(t.MSG, "a::MSG", Contents("Constant", data=b"x", align=1))]), "Duplicate"))

out = sys.argv[1]

# The same program with a check that fails: exit code 10 through b.ne and `b _exit`.
objects = t.objects()
main = objects[0].definitions[0]
words = bytearray(main.contents.code.bytes)
at = words.find(bytes.fromhex("0a0480d2"))  # mov x10, #0x20
assert at > 0
words[at:at + 4] = bytes.fromhex("0a0580d2")  # mov x10, #0x28
main.contents.code.bytes = bytes(words)
open(f"{out}/fail.o", "wb").write(link_macho_object(objects))

# 100 MiB of code between main and greet: the bl resolves in place across it.
objects = t.objects()
pad = Definition(Function("a::padding"), "a::padding",
                 Contents("Code", code=Code(bytes(100 << 20), [])))
defs = objects[0].definitions
fail = [d for d in defs if d.name == "a::fail"][0]
defs.remove(fail)
defs.insert(1, fail)
defs.insert(2, pad)
open(f"{out}/far.o", "wb").write(link_macho_object(objects))

print(f"{sum(results)}/{len(results)} error cases pass")
sys.exit(0 if all(results) else 1)
