"""Reference MH_OBJECT writer for Rattle's link crate (package P3.7).

This is the tested model that the Rattle files under compiler/backend/link/src/macho/ translate.
Each part below is named after the Rattle module that mirrors it:

  section   -> link/src/section.rt   (Sizes with a page parameter; only what the writer needs)
  format    -> link/src/macho/format.rt
  symbols   -> link/src/macho/symbols.rt
  relocations -> link/src/macho/relocations.rt
  object    -> link/src/macho/object.rt

The data model mirrors object/: Symbol, Contents, Code, Relocation(offset, field, target),
Pointer(offset, target, addend), Definition, foreign Declarations. Field names are those of
P3.5's arm64 kinds: Branch26, Cond19, AdrpAdd, AdrpLdr, MovWide, Abs64.
"""

import struct

# ---------------------------------------------------------------- object model (object/src)


class Sym:
    """object::Symbol. kind is one of Function, Static, ThreadLocal, Runtime, Marker, Recipe,
    Thunk, Descriptors, Shortcut. For Function of a foreign item, `foreign` holds the name."""

    def __init__(self, kind, ident):
        self.kind, self.ident = kind, ident

    def key(self):
        return (self.kind, self.ident)

    def __repr__(self):
        return f"{self.kind}({self.ident})"


def Function(i):
    return Sym("Function", i)


def Static(i):
    return Sym("Static", i)


def ThreadLocal(i):
    return Sym("ThreadLocal", i)


def Shortcut(i):
    return Sym("Shortcut", i)


def Runtime(name):
    return Sym("Runtime", name)


def Marker(name):
    return Sym("Marker", name)


def foreign_id(name):
    return "extern::" + name


class Code:
    def __init__(self, data, relocations):
        self.bytes = bytes(data)
        self.relocations = relocations  # [Relocation]


class Contents:
    # kind: Code, Constant, Variable, Zeroed, ThreadLocal, Cache
    def __init__(self, kind, code=None, data=b"", pointers=(), size=0, align=1):
        self.kind = kind
        self.code = code
        self.data = bytes(data)
        self.pointers = list(pointers)
        self._size = size
        self._align = align

    def size(self):
        if self.kind == "Code":
            return len(self.code.bytes)
        if self.kind in ("Constant", "Variable"):
            return len(self.data)
        return self._size

    def align(self):
        if self.kind == "Code":
            return 1
        return self._align

    def relocations(self):
        return self.code.relocations if self.kind == "Code" else []


class Relocation:
    def __init__(self, offset, field, target):
        self.offset, self.field, self.target = offset, field, target


class Pointer:
    def __init__(self, offset, target, addend=0):
        self.offset, self.target, self.addend = offset, target, addend


class Definition:
    def __init__(self, symbol, name, contents):
        self.symbol, self.name, self.contents = symbol, name, contents


class Object:
    """definitions, foreign imports (names of foreign functions, as Declaration::foreign makes
    them) and other imports (symbols of items that other objects define)."""

    def __init__(self, definitions, foreign_imports, imports=()):
        self.definitions = definitions
        self.foreign_imports = foreign_imports
        self.imports = list(imports)

    def imported_keys(self):
        return {Function(foreign_id(n)).key() for n in self.foreign_imports} | {
            s.key() for s in self.imports}


class Scope:
    """symbols.rt Scope: an object's items (indices first..first+count) and its imports."""

    def __init__(self, first, count, imported):
        self.first, self.count, self.imported = first, count, imported

    def declares(self, symbol, index):
        return self.first <= index < self.first + self.count or symbol.key() in self.imported


def is_from_runtime(symbol):
    return symbol.kind == "Runtime"


class LinkError(Exception):
    pass


# ---------------------------------------------------------------- section (link/src/section.rt)

ELF_PAGE_BYTES = 4096
MACOS_PAGE_BYTES = 16384
MAX_IMAGE_BYTES = (1 << 35) // 6 * 4096 - (1 << 44) - (1 << 31) - (1 << 21) - 4096
POINTER_ENTRY_BYTES = 24

POINTERS, RODATA, TEXT, DATA, BSS, TABLES, LOCALS = range(7)


def section_of(contents):
    k = contents.kind
    if k == "Code":
        return TEXT
    if k == "Constant" and not contents.pointers:
        return RODATA
    if k in ("Constant", "Variable"):
        return DATA
    if k == "Zeroed":
        return BSS
    if k == "Cache":
        return TABLES
    return LOCALS


def padding_at(address, align):
    return (align - (address & (align - 1))) & (align - 1)


def slack(contents):
    odd = contents.size() % 16
    extra = max(contents.align() - 1, 0)
    return extra // 16 * 16 + ((odd + extra % 16 + 15) // 16 * 16 - odd)


def room_for(section, contents):
    if section == POINTERS:
        return POINTER_ENTRY_BYTES * len(contents.pointers)
    if section_of(contents) == section:
        return contents.size() + slack(contents)
    return 0


class Sizes:
    def __init__(self, page):
        self.page = page
        self.size = [0] * 7
        self.align = page
        self.widest = (page, 0, 0)  # align, slot, room

    def in_pages(self, size):
        return (size // self.page + 1) * self.page

    def add(self, contents):
        grown = [self.size[s] + room_for(s, contents) for s in range(7)]
        align = contents.align()
        largest = max(self.align, align)
        overhead = 8 * self.page
        if sum(grown) + (largest - self.page) > MAX_IMAGE_BYTES - overhead:
            raise LinkError("TooLarge")
        if align > self.widest[0] and section_of(contents) == LOCALS:
            self.widest = (align, self.size[LOCALS], grown[LOCALS] - self.size[LOCALS])
        self.size = grown
        self.align = largest

    def start(self, section):
        at = self.page
        for s in range(section):
            at += self.in_pages(self.size[s])
        return at

    def locals_end(self):
        return self.start(LOCALS) + self.in_pages(self.size[LOCALS])

    def first_local(self):
        start = self.start(LOCALS)
        return start + padding_at(start, self.widest[0])

    def moved(self, slot):
        align, wslot, room = self.widest
        spare = align - self.page
        if slot < wslot:
            return slot + (room - spare)
        if slot == wslot:
            return 0
        return max(slot - spare, 0)

    def slot_address(self, section, slot):
        if section == LOCALS:
            return self.first_local() + self.moved(slot)
        return self.start(section) + slot

    def site(self, contents, slot):
        start = self.slot_address(section_of(contents), slot)
        padding = padding_at(start, contents.align())
        return start + padding, padding


class Layout:
    """link::Layout::new_paged: every item's slot and address, from where the image starts."""

    def __init__(self, objects, page):
        self.sizes = Sizes(page)
        self.items = []  # (definition, slot, owner index)
        self.table = {}
        for o, obj in enumerate(objects):
            for d in obj.definitions:
                align = d.contents.align()
                if align == 0 or align & (align - 1):
                    raise LinkError(f"BadAlignment({d.name})")
                section = section_of(d.contents)
                slot = self.sizes.size[section]
                self.sizes.add(d.contents)
                if d.symbol.key() in self.table:
                    raise LinkError(f"Duplicate({d.name})")
                self.table[d.symbol.key()] = len(self.items)
                self.items.append((d, slot, o))

    def site(self, index):
        d, slot, _ = self.items[index]
        return self.sizes.site(d.contents, slot)

    def address(self, marker):
        s = self.sizes
        return {
            "LoadAddress": 0,
            "PointersStart": s.start(POINTERS),
            "PointersEnd": s.start(POINTERS) + s.size[POINTERS],
            "LocalsStart": s.start(LOCALS),
            "LocalsEnd": s.locals_end(),
            "FirstLocal": s.first_local(),
            "LocalsAlign": s.widest[0],
        }[marker]


# ---------------------------------------------------------------- format (link/src/macho/format.rt)

MH_MAGIC_64 = 0xFEEDFACF
CPU_TYPE_ARM64 = 0x0100000C
CPU_SUBTYPE_ARM64_ALL = 0
MH_OBJECT = 1
LC_SYMTAB = 0x2
LC_DYSYMTAB = 0xB
LC_SEGMENT_64 = 0x19
LC_BUILD_VERSION = 0x32
PLATFORM_MACOS = 1
MIN_MACOS = 11 << 16  # 11.0.0, the first arm64 release

HEADER_BYTES = 32
SEGMENT_BYTES = 72
SECTION_BYTES = 80
BUILD_VERSION_BYTES = 24
SYMTAB_BYTES = 24
DYSYMTAB_BYTES = 80
NLIST_BYTES = 16
RELOCATION_BYTES = 8

S_REGULAR = 0
S_ZEROFILL = 1
S_ATTR_PURE_INSTRUCTIONS = 0x80000000
S_ATTR_SOME_INSTRUCTIONS = 0x400

N_EXT = 0x01
N_UNDF = 0x0
N_SECT = 0xE

ARM64_RELOC_UNSIGNED = 0
ARM64_RELOC_BRANCH26 = 2
ARM64_RELOC_PAGE21 = 3
ARM64_RELOC_PAGEOFF12 = 4
ARM64_RELOC_GOT_LOAD_PAGE21 = 5
ARM64_RELOC_GOT_LOAD_PAGEOFF12 = 6
ARM64_RELOC_ADDEND = 10

VM_PROT_ALL = 7

# The object's sections in order; the index in this list plus one is the Mach-O section number.
# (layout section, segment, section name, flags)
MACHO_SECTIONS = [
    (TEXT, "__TEXT", "__text", S_REGULAR | S_ATTR_PURE_INSTRUCTIONS | S_ATTR_SOME_INSTRUCTIONS),
    (RODATA, "__TEXT", "__const", S_REGULAR),
    (DATA, "__DATA", "__data", S_REGULAR),
    (BSS, "__DATA", "__bss", S_ZEROFILL),
    (TABLES, "__DATA", "__rattle_tables", S_ZEROFILL),
    (LOCALS, "__DATA", "__rattle_tls", S_ZEROFILL),
]
IN_FILE = 3  # the first three have bytes in the file


def number_of(section):
    for i, s in enumerate(MACHO_SECTIONS):
        if s[0] == section:
            return i + 1
    raise LinkError("no Mach-O section for " + str(section))


def name16(text):
    b = text.encode()
    assert len(b) <= 16
    return b + bytes(16 - len(b))


def relocation_entry(address, symbol, pcrel, length, extern, kind):
    assert 0 <= address < (1 << 31) and 0 <= symbol < (1 << 24)
    info = symbol | (pcrel << 24) | (length << 25) | (extern << 27) | (kind << 28)
    return struct.pack("<iI", address, info)


def nlist(strx, kind, sect, desc, value):
    return struct.pack("<IBBHQ", strx, kind, sect, desc, value)


# ---------------------------------------------------------------- symbols (link/src/macho/symbols.rt)

LOCAL_MARKERS = ["PointersStart", "PointersEnd", "LocalsStart", "LocalsEnd", "FirstLocal"]
LOAD_ADDRESS_NAME = "__mh_execute_header"
START_NAME = "_main"


class Target:
    """What a reference resolves to in the object: an item or marker of the object ("local"), a
    foreign item ("foreign"), or the image's header plus `addend` ("base"), whose distance from the
    load address is the constant `addend`."""

    def __init__(self, kind, symbol, section=None, address=0, addend=0):
        self.kind = kind
        self.symbol, self.section, self.address, self.addend = symbol, section, address, addend


class SymbolTable:
    """One local per item, the local markers, `_main`, then the undefined symbols."""

    def __init__(self, layout, addresses, foreign):
        self.layout = layout
        self.addresses = addresses  # layout address -> object address, per section
        self.strings = bytearray(b"\0")
        self.entries = bytearray()
        n = len(layout.items)
        for index in range(n):
            d, _, _ = layout.items[index]
            section = section_of(d.contents)
            address, _ = layout.site(index)
            self._add(d.name, N_SECT, number_of(section), addresses(section, address))
        locals_start = layout.sizes.start(LOCALS)
        for marker in LOCAL_MARKERS:
            self._add("rattle." + marker, N_SECT, number_of(LOCALS),
                      addresses(LOCALS, self.marker_address(marker)))
        self.local_count = n + len(LOCAL_MARKERS)

        start = layout.table.get(Runtime("Start").key())
        if start is None:
            raise LinkError("NoStart")
        address, _ = layout.site(start)
        self._add(START_NAME, N_SECT | N_EXT, number_of(TEXT), addresses(TEXT, address))
        self.defined_count = 1

        names = sorted([LOAD_ADDRESS_NAME] + ["_" + f for f in foreign])
        self.undefined = {}
        self.foreign = {}  # key of the foreign function's symbol -> its undefined symbol
        for name in names:
            index = self.local_count + self.defined_count + len(self.undefined)
            self.undefined[name] = index
            if name != LOAD_ADDRESS_NAME:
                self.foreign[Function(foreign_id(name[1:])).key()] = index
            self._add(name, N_UNDF | N_EXT, 0, 0)
        if self.count() >= 1 << 24:
            raise LinkError("TooLarge")

    def marker_address(self, marker):
        layout = self.layout
        if marker in ("PointersStart", "PointersEnd"):
            # Nothing is in the runtime's list of pointers: dyld fills them in.
            return layout.sizes.start(LOCALS)
        return layout.address(marker)

    def _add(self, name, kind, sect, value):
        self.entries += nlist(len(self.strings), kind, sect, 0, value)
        self.strings += name.encode() + b"\0"

    def count(self):
        return len(self.entries) // NLIST_BYTES

    def resolve(self, scope, target, user):
        """Where a reference from `user`, of the object of `scope`, to `target` goes."""
        layout = self.layout
        if target.kind == "Marker":
            m = target.ident
            if m in ("LoadAddress", "LocalsAlign"):
                return Target("base", self.undefined[LOAD_ADDRESS_NAME], addend=layout.address(m))
            i = len(layout.items) + LOCAL_MARKERS.index(m)
            return Target("local", i, LOCALS, self.addresses(LOCALS, self.marker_address(m)))
        index = layout.table.get(target.key())
        if index is not None:
            if not is_from_runtime(target) and not scope.declares(target, index):
                raise LinkError(f"UnknownTarget({user.name}, {target})")
            d, _, _ = layout.items[index]
            section = section_of(d.contents)
            address, _ = layout.site(index)
            return Target("local", index, section, self.addresses(section, address))
        if target.key() in self.foreign and target.key() in scope.imported:
            return Target("foreign", self.foreign[target.key()])
        raise LinkError(f"UnknownTarget({user.name}, {target})")


# ---------------------------------------------------------------- relocations (link/src/macho/relocations.rt)

LOAD_IMMEDIATE = 0xF9400000  # ldr xd, [xn, #0]
REGISTERS = 0x3FF  # rd and rn of an add or a load
MAX_ADDEND = 1 << 23


def word_at(code, offset):
    return struct.unpack_from("<I", code, offset)[0]


def put_word(code, offset, word):
    struct.pack_into("<I", code, offset, word & 0xFFFFFFFF)


def clear_page(word):
    """adrp with its 21-bit immediate zeroed, as ld expects."""
    return word & 0x9F00001F


def clear_offset(word):
    return word & 0xFFC003FF


def branch_to(word, distance, bits):
    """b/bl (26 bits at 0) or b.cond/cbz (19 bits at 5), if `distance` reaches."""
    if distance % 4:
        return None
    steps = distance >> 2
    if not -(1 << (bits - 1)) <= steps < (1 << (bits - 1)):
        return None
    mask = (1 << bits) - 1
    if bits == 26:
        return (word & 0xFC000000) | (steps & mask)
    return (word & 0xFF00001F) | ((steps & mask) << 5)


class Relocator:
    """Patches one section's bytes and collects its relocation entries."""

    def __init__(self, symbols):
        self.symbols = symbols
        self.entries = bytearray()

    def emit(self, address, symbol, pcrel, length, kind):
        self.entries += relocation_entry(address, symbol, pcrel, length, 1, kind)

    def emit_addend(self, address, addend):
        if addend:
            if addend >= MAX_ADDEND:
                raise LinkError("TooFar")
            self.entries += relocation_entry(address, addend & 0xFFFFFF, 0, 2, 0, ARM64_RELOC_ADDEND)

    def page_pair(self, code, offset, place, target, page_kind, offset_kind):
        put_word(code, offset, clear_page(word_at(code, offset)))
        put_word(code, offset + 4, clear_offset(word_at(code, offset + 4)))
        self.emit_addend(place, target.addend)
        self.emit(place, target.symbol, 1, 2, page_kind)
        self.emit_addend(place + 4, target.addend)
        self.emit(place + 4, target.symbol, 0, 2, offset_kind)

    def code(self, scope, definition, code, place):
        """`code` is a bytearray of the item, which starts at `place` in its section, and at
        object address `address`."""
        section_address = self.section_address
        for r in definition.contents.relocations():
            target = self.symbols.resolve(scope, r.target, definition)
            at = place + r.offset
            field = r.field
            if field in ("Branch26", "Cond19", "Branch26OrStub", "Cond19OrStub"):
                # Within __text, a branch is resolved here, which ld keeps as one atom. Elsewhere
                # only a b or bl can go, to ld.
                bits = 26 if field.startswith("Branch26") else 19
                if target.kind == "local" and target.section == TEXT:
                    word = branch_to(word_at(code, r.offset),
                                     target.address - (section_address + at), bits)
                    if word is None:
                        raise LinkError(f"TooFar({definition.name})")
                    put_word(code, r.offset, word)
                elif bits == 26 and target.kind != "base":
                    put_word(code, r.offset, word_at(code, r.offset) & 0xFC000000)
                    self.emit(at, target.symbol, 1, 2, ARM64_RELOC_BRANCH26)
                else:
                    raise LinkError(f"TooFar({definition.name})")
            elif field == "AdrpAdd" and target.kind == "foreign":
                # A foreign item's address is in its GOT entry, so the add becomes a load.
                second = word_at(code, r.offset + 4) & REGISTERS
                put_word(code, r.offset + 4, LOAD_IMMEDIATE | second)
                self.page_pair(code, r.offset, at, target,
                               ARM64_RELOC_GOT_LOAD_PAGE21, ARM64_RELOC_GOT_LOAD_PAGEOFF12)
            elif field in ("AdrpAdd", "AdrpLdr"):
                # ld scales the offset of a load or store by its size, as the instruction gives it.
                if target.kind == "foreign":
                    raise LinkError(f"Malformed({definition.name})")
                self.page_pair(code, r.offset, at, target, ARM64_RELOC_PAGE21, ARM64_RELOC_PAGEOFF12)
            elif field == "MovWide":
                if target.kind != "base":
                    raise LinkError(f"Malformed({definition.name})")
                for i in range(4):
                    w = word_at(code, r.offset + 4 * i)
                    chunk = (target.addend >> (16 * i)) & 0xFFFF
                    put_word(code, r.offset + 4 * i, (w & 0xFFE0001F) | (chunk << 5))
            elif field == "Abs64":
                if target.kind != "base":
                    raise LinkError(f"Malformed({definition.name})")
                struct.pack_into("<Q", code, r.offset, target.addend)
            else:
                raise LinkError(f"Malformed({definition.name})")

    def pointers(self, scope, definition, data, place):
        for p in definition.contents.pointers:
            target = self.symbols.resolve(scope, p.target, definition)
            # The eight bytes hold the addend; dyld adds the target's address.
            struct.pack_into("<Q", data, p.offset, (target.addend + p.addend) & ((1 << 64) - 1))
            self.emit(place + p.offset, target.symbol, 0, 3, ARM64_RELOC_UNSIGNED)


# ---------------------------------------------------------------- object (link/src/macho/object.rt)


def align_up(value, align):
    return value + padding_at(value, align)


def link_macho_object(objects):
    page = MACOS_PAGE_BYTES
    layout = Layout(objects, page)
    sizes = layout.sizes

    # Imports of other objects' items must be defined; foreign functions that no object defines
    # are undefined symbols.
    for obj in objects:
        for symbol in obj.imports:
            if symbol.key() not in layout.table:
                raise LinkError(f"Undefined({symbol})")
    foreign = []
    for obj in objects:
        for name in obj.foreign_imports:
            if name not in foreign and Function(foreign_id(name)).key() not in layout.table:
                foreign.append(name)

    # Every item must be aligned where ld puts its section, which is a multiple of a page.
    for d, _, _ in layout.items:
        if d.contents.align() > page:
            raise LinkError(f"BadAlignment({d.name})")

    # Each section's room in the object, and where it starts there.
    def room(section):
        if section == LOCALS:
            return sizes.in_pages(sizes.size[LOCALS])
        return sizes.size[section]

    starts = {}
    at = 0
    for section, _, _, _ in MACHO_SECTIONS:
        at = align_up(at, page)
        starts[section] = at
        at += room(section)
    vm_size = at

    def addresses(section, layout_address):
        return starts[section] + (layout_address - sizes.start(section))

    for section, _, _, _ in MACHO_SECTIONS[:IN_FILE]:
        if room(section) >= 1 << 31:
            raise LinkError("TooLarge")
    symbols = SymbolTable(layout, addresses, foreign)
    scopes = []
    first = 0
    for obj in objects:
        scopes.append(Scope(first, len(obj.definitions), obj.imported_keys()))
        first += len(obj.definitions)

    # The bytes of the sections in the file, and their relocations.
    contents = {}
    relocations = {}
    for section, _, _, _ in MACHO_SECTIONS[:IN_FILE]:
        out = bytearray()
        relocator = Relocator(symbols)
        relocator.section_address = starts[section]
        for index, (d, slot, owner) in enumerate(layout.items):
            scope = scopes[owner]
            if section_of(d.contents) != section:
                continue
            address, padding = layout.site(index)
            place = address - sizes.start(section)
            assert place == len(out) + padding
            after = slack(d.contents) - padding
            out += bytes(padding)
            if d.contents.kind == "Code":
                code = bytearray(d.contents.code.bytes)
                relocator.code(scope, d, code, place)
                out += code
            else:
                data = bytearray(d.contents.data)
                relocator.pointers(scope, d, data, place)
                out += data
            out += bytes(after)
        assert len(out) == room(section)
        if len(out) >= 1 << 31:
            raise LinkError("TooLarge")
        contents[section] = bytes(out)
        relocations[section] = bytes(relocator.entries)

    # Where everything is in the file.
    commands = SEGMENT_BYTES + SECTION_BYTES * len(MACHO_SECTIONS) + BUILD_VERSION_BYTES + SYMTAB_BYTES + DYSYMTAB_BYTES
    offset = HEADER_BYTES + commands
    file_offsets = {}
    for section, _, _, _ in MACHO_SECTIONS[:IN_FILE]:
        offset = align_up(offset, 16)
        file_offsets[section] = offset
        offset += len(contents[section])
    file_end = offset
    first = file_offsets[MACHO_SECTIONS[0][0]]
    relocation_offsets = {}
    offset = align_up(offset, 8)
    for section, _, _, _ in MACHO_SECTIONS[:IN_FILE]:
        relocation_offsets[section] = offset
        offset += len(relocations[section])
    symbol_offset = align_up(offset, 8)
    string_offset = symbol_offset + len(symbols.entries)
    strings = bytes(symbols.strings) + bytes(padding_at(len(symbols.strings), 8))
    total = string_offset + len(strings)
    if total >= 1 << 32:
        raise LinkError("TooLarge")

    out = bytearray()
    out += struct.pack("<IiiIIIII", MH_MAGIC_64, CPU_TYPE_ARM64, CPU_SUBTYPE_ARM64_ALL, MH_OBJECT,
                       4, commands, 0, 0)
    out += struct.pack("<II", LC_SEGMENT_64, SEGMENT_BYTES + SECTION_BYTES * len(MACHO_SECTIONS))
    out += name16("")
    out += struct.pack("<QQQQiiII", 0, vm_size, first, file_end - first, VM_PROT_ALL, VM_PROT_ALL,
                       len(MACHO_SECTIONS), 0)
    align_exponent = page.bit_length() - 1
    for section, segment, name, flags in MACHO_SECTIONS:
        in_file = section in contents
        out += name16(name) + name16(segment)
        out += struct.pack("<QQIIIIIIII", starts[section], room(section),
                           file_offsets[section] if in_file else 0, align_exponent,
                           relocation_offsets[section] if in_file and relocations[section] else 0,
                           len(relocations[section]) // RELOCATION_BYTES if in_file else 0,
                           flags, 0, 0, 0)
    out += struct.pack("<IIIIII", LC_BUILD_VERSION, BUILD_VERSION_BYTES, PLATFORM_MACOS, MIN_MACOS, 0, 0)
    out += struct.pack("<IIIIII", LC_SYMTAB, SYMTAB_BYTES, symbol_offset, symbols.count(),
                       string_offset, len(strings))
    undefined_count = len(symbols.undefined)
    out += struct.pack("<II", LC_DYSYMTAB, DYSYMTAB_BYTES)
    out += struct.pack("<IIIIII", 0, symbols.local_count, symbols.local_count, symbols.defined_count,
                       symbols.local_count + symbols.defined_count, undefined_count)
    out += bytes(4 * 12)
    assert len(out) == HEADER_BYTES + commands
    for section, _, _, _ in MACHO_SECTIONS[:IN_FILE]:
        out += bytes(file_offsets[section] - len(out))
        out += contents[section]
    out += bytes(align_up(len(out), 8) - len(out))
    for section, _, _, _ in MACHO_SECTIONS[:IN_FILE]:
        assert len(out) == relocation_offsets[section]
        out += relocations[section]
    out += bytes(symbol_offset - len(out))
    out += symbols.entries
    out += strings
    assert len(out) == total
    return bytes(out)
