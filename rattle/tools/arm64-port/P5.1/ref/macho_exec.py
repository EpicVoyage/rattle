#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""macho_exec.py OUT OBJECT.o... : the reference for P5.1's executable writer.

Links N arm64 Mach-O relocatable objects (MH_OBJECT) into one signed MH_EXECUTE that loads
/usr/lib/libSystem.B.dylib, with no `cc`, `ld` or `codesign`. Every symbol that no object defines
(except `__mh_execute_header`, which is the image's header) is imported from libSystem.

Format choices (see README.md):
- segments __PAGEZERO, __TEXT (header, code, stubs, constants), __DATA_CONST (GOT, __DATA,__const),
  __DATA (variables, thread-local descriptors, then every zero-fill section), __LINKEDIT; 16 KiB pages;
- imports and rebases as classic LC_DYLD_INFO_ONLY opcodes, all bound at launch (no lazy binding):
  calls to imports go through 12-byte stubs (adrp/ldr/br x16) and a GOT slot;
- LC_MAIN at `_main`, LC_LOAD_DYLINKER, LC_LOAD_DYLIB, LC_BUILD_VERSION (the largest minos and sdk
  of the inputs), LC_UUID (from the content), LC_SYMTAB, LC_DYSYMTAB, LC_CODE_SIGNATURE;
- an ad hoc signature as `codesign -s -` writes it: a SuperBlob with a CodeDirectory (v 0x20400,
  SHA-256, 4 KiB pages, 2 special slots, flags adhoc), empty requirements and an empty CMS wrapper.

Not linked in: __LD,__compact_unwind, __eh_frame and debug sections (no unwind info is written).
"""
import hashlib
import os
import struct
import sys

PAGE = 0x4000
SIGN_PAGE = 0x1000
BASE = 0x1_0000_0000

# load commands
LC_SEGMENT_64, LC_SYMTAB, LC_DYSYMTAB, LC_LOAD_DYLIB, LC_LOAD_DYLINKER = 0x19, 0x2, 0xB, 0xC, 0xE
LC_UUID, LC_CODE_SIGNATURE, LC_BUILD_VERSION = 0x1B, 0x1D, 0x32
LC_DYLD_INFO_ONLY, LC_MAIN = 0x80000022, 0x80000028
# section types and attributes
S_ZEROFILL, S_CSTRING_LITERALS, S_NON_LAZY_SYMBOL_POINTERS, S_SYMBOL_STUBS = 0x1, 0x2, 0x6, 0x8
S_GB_ZEROFILL, S_THREAD_LOCAL_REGULAR, S_THREAD_LOCAL_ZEROFILL = 0xC, 0x11, 0x12
S_THREAD_LOCAL_VARIABLES = 0x13
S_ATTR_PURE_INSTRUCTIONS, S_ATTR_SOME_INSTRUCTIONS, S_ATTR_DEBUG = 0x80000000, 0x400, 0x02000000
ZEROFILL = (S_ZEROFILL, S_GB_ZEROFILL, S_THREAD_LOCAL_ZEROFILL)
# nlist
N_STAB, N_PEXT, N_TYPE, N_EXT = 0xE0, 0x10, 0x0E, 0x01
N_UNDF, N_ABS, N_SECT = 0x0, 0x2, 0xE
# relocations
(R_UNSIGNED, R_SUBTRACTOR, R_BRANCH26, R_PAGE21, R_PAGEOFF12, R_GOT_PAGE21, R_GOT_PAGEOFF12,
 R_POINTER_TO_GOT, R_TLVP_PAGE21, R_TLVP_PAGEOFF12, R_ADDEND) = range(11)
# header flags
MH_NOUNDEFS, MH_DYLDLINK, MH_TWOLEVEL, MH_PIE, MH_HAS_TLV = 0x1, 0x4, 0x80, 0x200000, 0x800000

LOAD_ADDRESS = b"__mh_execute_header"
ENTRY = b"_main"
LIBSYSTEM = b"/usr/lib/libSystem.B.dylib"
DYLINKER = b"/usr/lib/dyld"
STUB_BYTES = 12


class LinkError(Exception):
    pass


def align(x, a):
    return (x + a - 1) & -a


def cstr(data, at):
    return data[at:data.index(b"\0", at)]


class Section:
    def __init__(self, obj, index, raw):
        self.obj, self.index = obj, index  # index: 1-based ordinal in its object
        self.name = raw[0:16].rstrip(b"\0")
        self.seg = raw[16:32].rstrip(b"\0")
        (self.addr, self.size, self.offset, self.align, self.reloff, self.nreloc,
         self.flags) = struct.unpack_from("<QQIIIII", raw, 32)
        self.type = self.flags & 0xFF
        self.out = None  # (output section, offset in it)

    def kept(self):
        if self.flags & S_ATTR_DEBUG or self.seg in (b"__LD", b"__DWARF"):
            return False
        return (self.seg, self.name) != (b"__TEXT", b"__eh_frame")

    def bytes(self):
        if self.type in ZEROFILL:
            return None
        return self.obj.data[self.offset:self.offset + self.size]


class Symbol:
    __slots__ = ("name", "type", "sect", "desc", "value")

    def __init__(self, name, type_, sect, desc, value):
        self.name, self.type, self.sect, self.desc, self.value = name, type_, sect, desc, value


class Object:
    def __init__(self, path, data):
        self.path, self.data = path, data
        magic, cpu, _, filetype, ncmds, _, self.flags, _ = struct.unpack_from("<8I", data, 0)
        if magic != 0xFEEDFACF or cpu != 0x0100000C or filetype != 1:
            raise LinkError(f"{path}: not an arm64 Mach-O object")
        self.sections, self.symbols = [], []
        self.minos = self.sdk = 0
        at = 32
        for _ in range(ncmds):
            cmd, size = struct.unpack_from("<II", data, at)
            if cmd == LC_SEGMENT_64:
                count = struct.unpack_from("<I", data, at + 64)[0]
                for j in range(count):
                    raw = data[at + 72 + 80 * j: at + 152 + 80 * j]
                    self.sections.append(Section(self, j + 1, raw))
            elif cmd == LC_SYMTAB:
                symoff, nsyms, stroff, _ = struct.unpack_from("<IIII", data, at + 8)
                for k in range(nsyms):
                    strx, t, s, d, v = struct.unpack_from("<IBBHQ", data, symoff + 16 * k)
                    self.symbols.append(Symbol(cstr(data, stroff + strx), t, s, d, v))
            elif cmd == LC_BUILD_VERSION:
                _, minos, sdk = struct.unpack_from("<III", data, at + 8)
                self.minos, self.sdk = max(self.minos, minos), max(self.sdk, sdk)
            at += size

    def relocations(self, sect):
        for k in range(sect.nreloc):
            address, info = struct.unpack_from("<iI", self.data, sect.reloff + 8 * k)
            if address < 0:
                raise LinkError(f"{self.path}: scattered relocation in {sect.name.decode()}")
            yield (address, info & 0xFFFFFF, (info >> 24) & 1, (info >> 25) & 3,
                   (info >> 27) & 1, info >> 28)


class OutSection:
    def __init__(self, seg, name, type_, flags):
        self.seg, self.name, self.type, self.flags = seg, name, type_, flags
        self.parts, self.align, self.size, self.addr = [], 0, 0, 0
        self.data = None
        self.reserved1 = self.reserved2 = 0

    def zerofill(self):
        return self.type in ZEROFILL


def uleb(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def sleb(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if (n == 0 and not b & 0x40) or (n == -1 and b & 0x40):
            out.append(b)
            return bytes(out)
        out.append(b | 0x80)


def export_trie(entries):
    """entries: list of (name bytes, flags, offset). A trie of one byte per edge, laid out in
    preorder; child offsets are ULEBs, so the layout is redone until it is stable."""
    root = {}
    for name, flags, address in entries:
        node = root
        for byte in name:
            node = node.setdefault(byte, {})
        node[None] = uleb(flags) + uleb(address)
    order = []

    def walk(node):
        order.append(node)
        for key in sorted(k for k in node if k is not None):
            walk(node[key])
    walk(root)
    place = {id(n): 0 for n in order}
    while True:
        out = bytearray()
        moved = False
        for node in order:
            if place[id(node)] != len(out):
                place[id(node)] = len(out)
                moved = True
            info = node.get(None, b"")
            out += uleb(len(info)) + info
            kids = sorted(k for k in node if k is not None)
            out.append(len(kids))
            for k in kids:
                out += bytes([k, 0]) + uleb(place[id(node[k])])
        if not moved:
            return bytes(out)


def link(objects, identifier):
    # ---- sections, in output order ----------------------------------------------------------------
    outs = {}
    text_names = [b"__text", b"__stubs", b"__const", b"__cstring", b"__literal4", b"__literal8",
                  b"__literal16"]
    for obj in objects:
        for s in obj.sections:
            if not s.kept() or (s.size == 0 and s.type not in ZEROFILL):
                continue
            seg = s.seg
            if seg == b"__DATA" and s.name == b"__const":
                seg = b"__DATA_CONST"
            if seg not in (b"__TEXT", b"__DATA_CONST", b"__DATA"):
                raise LinkError(f"{obj.path}: section {seg.decode()},{s.name.decode()}")
            key = (seg, s.name)
            if key not in outs:
                outs[key] = OutSection(seg, s.name, s.type, s.flags & 0xFFFFFF00)
            o = outs[key]
            if o.type != s.type:
                raise LinkError(f"{obj.path}: {s.name.decode()} has another type")
            o.flags |= s.flags & 0xFFFFFF00
            o.parts.append(s)
    order = list(outs)

    def rank(key):
        seg, name = key
        o = outs[key]
        if seg == b"__TEXT":
            return (0, text_names.index(name) if name in text_names else len(text_names),
                    order.index(key))
        if seg == b"__DATA_CONST":
            return (1, 0 if name == b"__got" else 1, order.index(key))
        tlv = {S_THREAD_LOCAL_VARIABLES: 1, S_THREAD_LOCAL_REGULAR: 2,
               S_THREAD_LOCAL_ZEROFILL: 3}.get(o.type, 0)
        # the thread-local zeros first, beside the template's data
        group = (4 if o.type == S_THREAD_LOCAL_ZEROFILL else 5) if o.zerofill() else tlv
        return (2, group, order.index(key))

    # ---- symbols: definitions, imports ------------------------------------------------------------
    defined = {}  # name -> (obj, Symbol)
    for obj in objects:
        for sym in obj.symbols:
            if sym.type & N_STAB or not sym.type & N_EXT:
                continue
            kind = sym.type & N_TYPE
            if kind == N_UNDF and sym.value:
                raise LinkError(f"{obj.path}: common symbol {sym.name.decode()}")
            if kind in (N_SECT, N_ABS):
                if sym.name in defined:
                    raise LinkError(f"duplicate symbol {sym.name.decode()}")
                defined[sym.name] = (obj, sym)
    if ENTRY not in defined:
        raise LinkError("no _main")
    imports = []  # names, in first-use order, sorted later
    import_set = set()
    for obj in objects:
        for sym in obj.symbols:
            if (sym.type & N_STAB == 0 and sym.type & N_TYPE == N_UNDF and sym.type & N_EXT
                    and sym.name not in defined and sym.name != LOAD_ADDRESS
                    and sym.name not in import_set):
                import_set.add(sym.name)
                imports.append(sym.name)
    imports.sort()

    # ---- the GOT and stubs: which targets need them ------------------------------------------------
    got_keys, stub_names = [], []
    got_seen, stub_seen = set(), set()

    def target_key(obj, symnum):
        sym = obj.symbols[symnum]
        if sym.type & N_TYPE == N_UNDF or sym.type & N_EXT:
            return ("name", sym.name)
        return ("local", id(obj), symnum)

    for obj in objects:
        for s in obj.sections:
            if not s.kept():
                continue
            for (_, symnum, _, _, extern, kind) in obj.relocations(s):
                if kind == R_GOT_PAGE21 or kind == R_GOT_PAGEOFF12:
                    if not extern:
                        raise LinkError(f"{obj.path}: GOT load of a section")
                    key = target_key(obj, symnum)
                    if key not in got_seen:
                        got_seen.add(key)
                        got_keys.append((key, obj, symnum))
                elif kind == R_BRANCH26 and extern:
                    name = obj.symbols[symnum].name
                    if name in import_set and name not in stub_seen:
                        stub_seen.add(name)
                        stub_names.append(name)
    stub_names.sort()
    for name in stub_names:  # each stub loads its import's GOT slot
        key = ("name", name)
        if key not in got_seen:
            got_seen.add(key)
            got_keys.append((key, None, None))
    # imports first, by name; then local targets in order of use
    got_keys.sort(key=lambda k: (0, k[0][1]) if k[0][0] == "name" and k[0][1] in import_set
                  else (1, 0))
    if stub_names:
        outs[(b"__TEXT", b"__stubs")] = OutSection(
            b"__TEXT", b"__stubs", S_SYMBOL_STUBS, S_ATTR_PURE_INSTRUCTIONS | S_ATTR_SOME_INSTRUCTIONS)
        outs[(b"__TEXT", b"__stubs")].align = 2
        outs[(b"__TEXT", b"__stubs")].size = STUB_BYTES * len(stub_names)
        outs[(b"__TEXT", b"__stubs")].reserved2 = STUB_BYTES
    if got_keys:
        outs[(b"__DATA_CONST", b"__got")] = OutSection(
            b"__DATA_CONST", b"__got", S_NON_LAZY_SYMBOL_POINTERS, 0)
        outs[(b"__DATA_CONST", b"__got")].align = 3
        outs[(b"__DATA_CONST", b"__got")].size = 8 * len(got_keys)
        order.append((b"__DATA_CONST", b"__got"))
    if stub_names:
        order.append((b"__TEXT", b"__stubs"))
    keys = sorted(outs, key=rank)
    for o in outs.values():
        for part in o.parts:
            o.size = align(o.size, 1 << part.align)
            part.out = (o, o.size)
            o.size += part.size
            o.align = max(o.align, part.align)

    segments = []
    for seg in (b"__TEXT", b"__DATA_CONST", b"__DATA"):
        sects = [outs[k] for k in keys if k[0] == seg]
        if sects or seg == b"__TEXT":
            segments.append([seg, sects])

    # ---- the load commands' size, then addresses --------------------------------------------------
    nsects = sum(len(s) for _, s in segments)
    commands = [72] + [72 + 80 * len(s) for _, s in segments] + [72]  # PAGEZERO, ..., LINKEDIT
    dylinker = align(12 + len(DYLINKER) + 1, 8)
    dylib = align(24 + len(LIBSYSTEM) + 1, 8)
    commands += [48, 24, 80, dylinker, 24, 24, 24, dylib, 16]
    sizeofcmds = sum(commands)
    ncmds = len(commands)

    address = BASE
    file_at = 0
    seg_info = []
    for seg, sects in segments:
        start = address
        start_file = file_at
        address = start + (32 + sizeofcmds if seg == b"__TEXT" else 0)
        file_end = start_file + (address - start)
        for o in sects:
            address = align(address, 1 << o.align)
            o.addr = address
            address += o.size
            if not o.zerofill():
                o.offset = start_file + (o.addr - (BASE if seg == b"__TEXT" else start))
                file_end = o.offset + o.size
            else:
                o.offset = 0
        vmsize = align(address - start, PAGE)
        filesize = align(file_end - start_file, PAGE)
        seg_info.append((seg, start, vmsize, start_file, filesize, sects))
        address = start + vmsize
        file_at = start_file + filesize
    linkedit_addr, linkedit_file = address, file_at
    text_seg = seg_info[0]
    seg_index = {info[0]: i + 1 for i, info in enumerate(seg_info)}  # PAGEZERO is 0

    tlv = [o for o in outs.values() if o.type in (S_THREAD_LOCAL_REGULAR, S_THREAD_LOCAL_ZEROFILL)]
    tlv_start = min((o.addr for o in tlv), default=0)
    has_tlv = any(o.type == S_THREAD_LOCAL_VARIABLES for o in outs.values())

    def section_address(obj, ordinal):
        s = obj.sections[ordinal - 1]
        if s.out is None:
            raise LinkError(f"{obj.path}: reference into {s.name.decode()}, which isn't linked")
        return s.out[0].addr + s.out[1] - s.addr

    def symbol_address(obj, sym):
        kind = sym.type & N_TYPE
        if kind == N_SECT:
            return section_address(obj, sym.sect) + sym.value
        if kind == N_ABS:
            return sym.value
        return None

    def resolve(obj, symnum):
        """('here', address) or ('import', name)."""
        sym = obj.symbols[symnum]
        if sym.type & N_TYPE != N_UNDF:
            return ("here", symbol_address(obj, sym))
        if sym.name in defined:
            o2, s2 = defined[sym.name]
            return ("here", symbol_address(o2, s2))
        if sym.name == LOAD_ADDRESS:
            return ("here", BASE)
        return ("import", sym.name)

    got = outs.get((b"__DATA_CONST", b"__got"))
    got_slot = {}
    for i, (key, _, _) in enumerate(got_keys):
        got_slot[key] = got.addr + 8 * i
    stubs = outs.get((b"__TEXT", b"__stubs"))
    stub_at = {name: stubs.addr + STUB_BYTES * i for i, name in enumerate(stub_names)}

    # ---- contents and fixups ------------------------------------------------------------------------
    rebases, binds = [], []  # (address), (name, address, addend)
    for o in outs.values():
        if not o.zerofill():
            o.data = bytearray(o.size)
    for o in outs.values():
        for part in o.parts:
            raw = part.bytes()
            if raw is not None:
                o.data[part.out[1]:part.out[1] + part.size] = raw
    for i, (key, obj, symnum) in enumerate(got_keys):
        slot = got.addr + 8 * i
        if key[0] == "name" and key[1] in import_set:
            binds.append((key[1], slot, 0))
        else:
            where = resolve(obj, symnum)
            struct.pack_into("<Q", got.data, 8 * i, where[1])
            rebases.append(slot)
    for i, name in enumerate(stub_names):
        here, slot = stubs.addr + STUB_BYTES * i, got_slot[("name", name)]
        pages = ((slot >> 12) - (here >> 12)) & 0x1FFFFF
        adrp = 0x90000010 | (pages & 3) << 29 | (pages >> 2) << 5
        ldr = 0xF9400210 | ((slot & 0xFFF) >> 3) << 10
        struct.pack_into("<III", stubs.data, STUB_BYTES * i, adrp, ldr, 0xD61F0200)

    for obj in objects:
        for s in obj.sections:
            if s.out is None or not s.nreloc:
                continue
            o, base = s.out
            if o.zerofill():
                raise LinkError(f"{obj.path}: relocations in zero-fill {s.name.decode()}")
            data = o.data
            addend = 0
            subtrahend = None
            for (offset, symnum, pcrel, length, extern, kind) in obj.relocations(s):
                at = base + offset
                place = o.addr + at
                if kind == R_ADDEND:
                    addend = symnum if symnum < 0x800000 else symnum - 0x1000000
                    continue
                if kind == R_SUBTRACTOR:
                    if not extern:
                        raise LinkError(f"{obj.path}: SUBTRACTOR of a section")
                    where = resolve(obj, symnum)
                    if where[0] != "here":
                        raise LinkError(f"{obj.path}: SUBTRACTOR of an import")
                    subtrahend = where[1]
                    continue
                if extern:
                    where = resolve(obj, symnum)
                else:
                    where = None
                word = struct.unpack_from("<I", data, at)[0] if length == 2 else None
                if kind == R_UNSIGNED:
                    size = 8 if length == 3 else 4
                    value = int.from_bytes(data[at:at + size], "little", signed=True)
                    if not extern:
                        target_sect = obj.sections[symnum - 1]
                        value = section_address(obj, symnum) + value
                        where = ("here", None)
                        _ = target_sect
                    elif where[0] == "here":
                        value = where[1] + value
                    if subtrahend is not None:
                        if where[0] != "here":
                            raise LinkError(f"{obj.path}: difference to an import")
                        value -= subtrahend
                        subtrahend = None
                        data[at:at + size] = (value & ((1 << 8 * size) - 1)).to_bytes(size, "little")
                        continue
                    if o.seg == b"__TEXT":
                        raise LinkError(f"{obj.path}: absolute pointer in {s.name.decode()}")
                    if size != 8:
                        raise LinkError(f"{obj.path}: 32-bit absolute pointer")
                    if o.type == S_THREAD_LOCAL_VARIABLES and where[0] == "here" and tlv and \
                            tlv_start <= value < max(t.addr + t.size for t in tlv):
                        value -= tlv_start  # a descriptor's offset in the template
                        struct.pack_into("<Q", data, at, value)
                        continue
                    if where[0] == "import":
                        struct.pack_into("<Q", data, at, 0)
                        binds.append((where[1], place, value))
                    else:
                        struct.pack_into("<Q", data, at, value & (2**64 - 1))
                        rebases.append(place)
                    continue
                if subtrahend is not None:
                    raise LinkError(f"{obj.path}: SUBTRACTOR without UNSIGNED")
                if not extern:
                    raise LinkError(f"{obj.path}: relocation kind {kind} of a section")
                if length != 2:
                    raise LinkError(f"{obj.path}: relocation kind {kind} of length {length}")
                if kind == R_BRANCH26:
                    if where[0] == "import":
                        target = stub_at[where[1]]
                    else:
                        imm = word & 0x3FFFFFF
                        target = where[1] + ((imm ^ 0x2000000) - 0x2000000) * 4
                    delta = target - place
                    if delta % 4 or not -(1 << 27) <= delta < (1 << 27):
                        raise LinkError(f"{obj.path}: a branch doesn't reach")
                    word = (word & 0xFC000000) | (delta >> 2) & 0x3FFFFFF
                elif kind in (R_PAGE21, R_GOT_PAGE21, R_TLVP_PAGE21):
                    if kind == R_GOT_PAGE21:
                        target = got_slot[target_key(obj, symnum)]
                    else:
                        if where[0] == "import":
                            raise LinkError(f"{obj.path}: adrp of an import")
                        target = where[1] + addend
                    pages = (target >> 12) - (place >> 12)
                    if not -(1 << 20) <= pages < (1 << 20):
                        raise LinkError(f"{obj.path}: adrp doesn't reach")
                    pages &= 0x1FFFFF
                    word = (word & 0x9F00001F) | (pages & 3) << 29 | (pages >> 2) << 5
                elif kind in (R_PAGEOFF12, R_GOT_PAGEOFF12, R_TLVP_PAGEOFF12):
                    if kind == R_GOT_PAGEOFF12:
                        target = got_slot[target_key(obj, symnum)]
                    else:
                        if where[0] == "import":
                            raise LinkError(f"{obj.path}: page offset of an import")
                        target = where[1] + addend
                    low = target & 0xFFF
                    if kind == R_TLVP_PAGEOFF12:
                        # ldr xt, [xn, #off] of the descriptor's pointer becomes add xt, xn, #off
                        if word & 0xFFC00000 != 0xF9400000:
                            raise LinkError(f"{obj.path}: TLVP page offset on no ldr")
                        word = 0x91000000 | low << 10 | (word & 0x3FF)
                    elif word & 0x3B000000 == 0x39000000:  # load or store, unsigned offset
                        scale = word >> 30
                        if word & 0x04800000 == 0x04800000 and scale == 0:
                            scale = 4  # a 128-bit SIMD&FP register
                        if low % (1 << scale):
                            raise LinkError(f"{obj.path}: unaligned page offset")
                        word = (word & 0xFFC003FF) | (low >> scale) << 10
                    elif word & 0x1F000000 == 0x11000000:  # add immediate
                        word = (word & 0xFFC003FF) | low << 10
                    else:
                        raise LinkError(f"{obj.path}: page offset on {word:#x}")
                else:
                    raise LinkError(f"{obj.path}: relocation kind {kind}")
                addend = 0
                struct.pack_into("<I", data, at, word)

    # ---- __LINKEDIT ---------------------------------------------------------------------------------
    def seg_of(addr):
        for i, (seg, start, vmsize, *_rest) in enumerate(seg_info):
            if start <= addr < start + vmsize:
                return i + 1, addr - start
        raise LinkError("fixup outside the segments")

    rebase = bytearray([0x11])  # REBASE_OPCODE_SET_TYPE_IMM | POINTER
    rebases.sort()
    i = 0
    current = None  # (segment, offset) of the next rebase
    while i < len(rebases):
        seg, off = seg_of(rebases[i])
        run = 1
        while i + run < len(rebases) and rebases[i + run] == rebases[i] + 8 * run and \
                seg_of(rebases[i + run])[0] == seg:
            run += 1
        if current is not None and current[0] == seg and off >= current[1]:
            if off > current[1]:
                rebase += b"\x30" + uleb(off - current[1])  # ADD_ADDR_ULEB
        else:
            rebase += bytes([0x20 | seg]) + uleb(off)  # SET_SEGMENT_AND_OFFSET_ULEB
        if run < 16:
            rebase.append(0x50 | run)  # DO_REBASE_IMM_TIMES
        else:
            rebase += b"\x60" + uleb(run)  # DO_REBASE_ULEB_TIMES
        current = (seg, off + 8 * run)
        i += run
    rebase.append(0)
    rebase += bytes(align(len(rebase), 8) - len(rebase))
    if len(rebases) == 0:
        rebase = bytearray()

    bind = bytearray([0x11])  # SET_DYLIB_ORDINAL_IMM 1
    binds.sort(key=lambda b: (b[0], b[1]))
    last = None
    for name, addr, addend in binds:
        if name != last:
            bind += b"\x40" + name + b"\0" + b"\x51"  # SET_SYMBOL_TRAILING_FLAGS_IMM, SET_TYPE_IMM
            last = name
        seg, off = seg_of(addr)
        bind += bytes([0x70 | seg]) + uleb(off)
        if addend:
            bind += b"\x60" + sleb(addend)
        bind.append(0x90)  # DO_BIND
        if addend:
            bind += b"\x60" + sleb(0)
    bind.append(0)
    bind += bytes(align(len(bind), 8) - len(bind))

    # symbols: locals, defined externals by name, imports by name
    out_sects = [o for _, _, _, _, _, sects in seg_info for o in sects]
    ordinal = {id(o): i + 1 for i, o in enumerate(out_sects)}
    locals_, exts = [], []
    for obj in objects:
        for sym in obj.symbols:
            if sym.type & N_STAB or sym.type & N_TYPE not in (N_SECT, N_ABS):
                continue
            if sym.type & N_TYPE == N_SECT:
                s = obj.sections[sym.sect - 1]
                if s.out is None:
                    continue
                n = (sym.name, N_SECT | (sym.type & N_EXT and not sym.type & N_PEXT), ordinal[id(s.out[0])],
                     0, symbol_address(obj, sym))
            else:
                n = (sym.name, N_ABS | (sym.type & N_EXT and not sym.type & N_PEXT), 0, 0, sym.value)
            (exts if sym.type & N_EXT and not sym.type & N_PEXT else locals_).append(n)
    exts.append((LOAD_ADDRESS, N_SECT | N_EXT, 1, 0x10, BASE))  # REFERENCED_DYNAMICALLY
    exts.sort(key=lambda n: n[0])
    undefs = [(name, N_UNDF | N_EXT, 0, 1 << 8, 0) for name in imports]
    all_syms = locals_ + exts + undefs
    strtab = bytearray(b" \0")
    symtab = bytearray()
    for name, t, sect, desc, value in all_syms:
        strx = len(strtab) if name else 0
        if name:
            strtab += name + b"\0"
        symtab += struct.pack("<IBBHQ", strx, t, sect, desc, value)
    strtab += bytes(align(len(strtab), 8) - len(strtab))
    import_index = {name: len(locals_) + len(exts) + i for i, name in enumerate(imports)}
    indirect = bytearray()
    if stubs is not None:
        stubs.reserved1 = 0
        for name in stub_names:
            indirect += struct.pack("<I", import_index[name])
    if got is not None:
        got.reserved1 = len(indirect) // 4
        for key, _, _ in got_keys:
            if key[0] == "name" and key[1] in import_set:
                indirect += struct.pack("<I", import_index[key[1]])
            else:
                indirect += struct.pack("<I", 0x80000000)  # INDIRECT_SYMBOL_LOCAL
    exports = export_trie([(n[0], 1 if n[2] and out_sects[n[2] - 1].type ==
                                 S_THREAD_LOCAL_VARIABLES else 0, n[4] - BASE)
                           for n in exts if n[1] & N_TYPE == N_SECT])
    exports += bytes(align(len(exports), 8) - len(exports))

    at = linkedit_file
    rebase_off = at if rebase else 0
    at += len(rebase)
    bind_off = at
    at += len(bind)
    export_off = at
    at += len(exports)
    symoff = at
    at += len(symtab)
    indirect_off = at if indirect else 0
    at = align(at + len(indirect), 8)
    stroff = at
    at += len(strtab)
    sig_off = align(at, 16)
    ident = identifier + b"\0"
    code_pages = (sig_off + SIGN_PAGE - 1) // SIGN_PAGE
    special = 2
    cd_size = 88 + len(ident) + 32 * (special + code_pages)
    requirements = struct.pack(">III", 0xFADE0C01, 12, 0)
    wrapper = struct.pack(">II", 0xFADE0B01, 8)
    sig_size = 12 + 3 * 8 + cd_size + len(requirements) + len(wrapper)
    file_size = sig_off + sig_size
    linkedit_size = file_size - linkedit_file

    minos = max(o.minos for o in objects) or 0x000D0000
    sdk = max(o.sdk for o in objects) or minos
    entry = symbol_address(*defined[ENTRY]) - BASE

    # ---- the file -----------------------------------------------------------------------------------
    flags = MH_NOUNDEFS | MH_DYLDLINK | MH_TWOLEVEL | MH_PIE | (MH_HAS_TLV if has_tlv else 0)
    head = bytearray(struct.pack("<8I", 0xFEEDFACF, 0x0100000C, 0, 2, ncmds, sizeofcmds, flags, 0))

    def segment(name, vmaddr, vmsize, fileoff, filesize, prot, sects, seg_flags=0):
        head.extend(struct.pack("<II16sQQQQIIII", LC_SEGMENT_64, 72 + 80 * len(sects), name,
                                vmaddr, vmsize, fileoff, filesize, prot, prot, len(sects), seg_flags))
        for o in sects:
            head.extend(struct.pack("<16s16sQQIIIIIIII", o.name, o.seg, o.addr, o.size, o.offset,
                                    o.align, 0, 0, o.type | o.flags, o.reserved1, o.reserved2, 0))

    segment(b"__PAGEZERO", 0, BASE, 0, 0, 0, [])
    for seg, start, vmsize, start_file, filesize, sects in seg_info:
        prot = 5 if seg == b"__TEXT" else 3
        filesize = filesize if seg != b"__TEXT" else filesize
        segment(seg, start, vmsize, start_file, filesize, prot, sects,
                0x10 if seg == b"__DATA_CONST" else 0)
    segment(b"__LINKEDIT", linkedit_addr, align(linkedit_size, PAGE), linkedit_file, linkedit_size,
            1, [])
    head += struct.pack("<12I", LC_DYLD_INFO_ONLY, 48, rebase_off, len(rebase), bind_off, len(bind),
                        0, 0, 0, 0, export_off, len(exports))
    head += struct.pack("<6I", LC_SYMTAB, 24, symoff, len(all_syms), stroff, len(strtab))
    head += struct.pack("<20I", LC_DYSYMTAB, 80, 0, len(locals_), len(locals_), len(exts),
                        len(locals_) + len(exts), len(undefs), 0, 0, 0, 0, 0, 0,
                        indirect_off, len(indirect) // 4, 0, 0, 0, 0)
    head += struct.pack("<III", LC_LOAD_DYLINKER, dylinker, 12) + DYLINKER.ljust(dylinker - 12, b"\0")
    uuid_at = len(head) + 8
    head += struct.pack("<II16s", LC_UUID, 24, bytes(16))
    head += struct.pack("<6I", LC_BUILD_VERSION, 24, 1, minos, sdk, 0)
    head += struct.pack("<IIQQ", LC_MAIN, 24, entry, 0)
    head += struct.pack("<IIIIII", LC_LOAD_DYLIB, dylib, 24, 2, 0x10000, 0x10000) + \
        LIBSYSTEM.ljust(dylib - 24, b"\0")
    head += struct.pack("<IIII", LC_CODE_SIGNATURE, 16, sig_off, sig_size)
    assert len(head) == 32 + sizeofcmds, (len(head), sizeofcmds)

    out = bytearray(sig_off)
    out[0:len(head)] = head
    for o in out_sects:
        if not o.zerofill():
            out[o.offset:o.offset + o.size] = o.data
    for part, off in ((rebase, rebase_off), (bind, bind_off), (exports, export_off),
                      (symtab, symoff), (indirect, indirect_off), (strtab, stroff)):
        if part:
            out[off:off + len(part)] = part

    # ---- UUID from the content, then the signature --------------------------------------------------
    hashes = [hashlib.sha256(out[i:min(i + SIGN_PAGE, sig_off)]).digest()
              for i in range(0, sig_off, SIGN_PAGE)]
    uuid = bytearray(hashlib.sha256(b"".join(hashes)).digest()[:16])
    uuid[6] = (uuid[6] & 0x0F) | 0x40  # as RFC 4122's version 4 marks it
    uuid[8] = (uuid[8] & 0x3F) | 0x80
    out[uuid_at:uuid_at + 16] = uuid
    hashes[0] = hashlib.sha256(out[0:min(SIGN_PAGE, sig_off)]).digest()

    text_filesize = text_seg[4]
    cd = bytearray(struct.pack(">9I4BI", 0xFADE0C02, cd_size, 0x20400, 0x2,
                               88 + len(ident) + 32 * special, 88, special, code_pages, sig_off,
                               32, 2, 0, 12, 0))
    cd += struct.pack(">IIIQQQQ", 0, 0, 0, 0, 0, text_filesize, 1)
    cd += ident
    cd += bytes(32)  # slot -2, the requirements: set below
    cd += bytes(32)  # slot -1, Info.plist: none
    cd[88 + len(ident):88 + len(ident) + 32] = hashlib.sha256(requirements).digest()
    for h in hashes:
        cd += h
    assert len(cd) == cd_size
    blob = struct.pack(">III", 0xFADE0CC0, sig_size, 3)
    first = 12 + 3 * 8
    blob += struct.pack(">II", 0, first)
    blob += struct.pack(">II", 2, first + cd_size)
    blob += struct.pack(">II", 0x10000, first + cd_size + len(requirements))
    blob += cd + requirements + wrapper
    assert len(blob) == sig_size
    return bytes(out) + blob


def main(argv):
    if len(argv) < 3:
        print("usage: macho_exec.py OUT OBJECT.o...", file=sys.stderr)
        return 2
    out = argv[1]
    objects = [Object(p, open(p, "rb").read()) for p in argv[2:]]
    try:
        image = link(objects, os.path.basename(out).encode())
    except LinkError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    # A new file each time: the kernel caches a signature per vnode.
    if os.path.exists(out):
        os.unlink(out)
    with open(out, "wb") as f:
        f.write(image)
    os.chmod(out, 0o755)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
