#!/usr/bin/env python3
# P1.1 container spike: builds one Rattle-style flat image (16 KiB pages) and packs it
#   (a) as a hand-made arm64 Mach-O executable, or
#   (b) as text.bin + data.bin for `ld -sectcreate` with pinned custom segments.
# The code bytes are identical in both: they reach rodata/data/bss/locals only by
# adrp-relative distances measured in image offsets (offset 0 = LoadAddress).
#
# usage: p11.py a  PROGRAM OUT            (writes an unsigned Mach-O; sign with codesign -s -)
#        p11.py b  PROGRAM OUTDIR         (writes text.bin, data.bin, layout.h, layout.mk)
#   PROGRAM: exit42 | data-svc | data-call | data-call-import
import struct, sys, os, hashlib

PAGE = 16384          # hw.pagesize on Apple Silicon; segment boundaries must be multiples
HEADER = PAGE         # the first page of the image holds the Mach-O header in (a)

def in_pages(size):   # Directory.antt in_pages with 16 KiB pages
    return (size // PAGE + 1) * PAGE

# ---------------------------------------------------------------- A64 encoder (tiny)
def movz_w(rd, imm): return 0x52800000 | (imm << 5) | rd
def movz_x(rd, imm): return 0xD2800000 | (imm << 5) | rd
RET = 0xD65F03C0
SVC80 = 0xD4001001
STP_FP_LR = 0xA9BF7BFD      # stp x29, x30, [sp, #-16]!
MOV_FP_SP = 0x910003FD      # mov x29, sp
LDP_FP_LR = 0xA8C17BFD      # ldp x29, x30, [sp], #16
def blr(rn): return 0xD63F0000 | (rn << 5)
def add_imm(rd, rn, imm): assert 0 <= imm < 4096; return 0x91000000 | (imm << 10) | (rn << 5) | rd
def add_reg(rd, rn, rm): return 0x8B000000 | (rm << 16) | (rn << 5) | rd
def add_w_reg(rd, rn, rm): return 0x0B000000 | (rm << 16) | (rn << 5) | rd
def ldr_x(rt, rn, off): assert off % 8 == 0 and off < 32768; return 0xF9400000 | ((off // 8) << 10) | (rn << 5) | rt
def str_x(rt, rn, off): assert off % 8 == 0 and off < 32768; return 0xF9000000 | ((off // 8) << 10) | (rn << 5) | rt
def ldr_w(rt, rn, off): assert off % 4 == 0 and off < 16384; return 0xB9400000 | ((off // 4) << 10) | (rn << 5) | rt
def str_w(rt, rn, off): assert off % 4 == 0 and off < 16384; return 0xB9000000 | ((off // 4) << 10) | (rn << 5) | rt
def cmp_reg(rn, rm): return 0xEB00001F | (rm << 16) | (rn << 5)     # subs xzr, xn, xm
def b_cond(cond, delta): return 0x54000000 | (((delta // 4) & 0x7FFFF) << 5) | cond
def b(delta): return 0x14000000 | ((delta // 4) & 0x3FFFFFF)
EQ = 0

def adrp(rd, pc, target):
    """adrp from image offset pc to the 4 KiB page of image offset target."""
    pages = (target >> 12) - (pc >> 12)
    assert -(1 << 20) <= pages < (1 << 20)
    imm = pages & 0x1FFFFF
    return 0x90000000 | ((imm & 3) << 29) | ((imm >> 2) << 5) | rd

class Asm:
    def __init__(self, base): self.base, self.words = base, []
    @property
    def pc(self): return self.base + 4 * len(self.words)
    def emit(self, *ws): self.words.extend(ws)
    def addr(self, rd, target):          # rd = load address + target (any image offset)
        self.emit(adrp(rd, self.pc, target))
        self.emit(add_imm(rd, rd, target & 0xFFF))
    def bytes(self): return b''.join(struct.pack('<I', w) for w in self.words)

# ---------------------------------------------------------------- the flat image
def layout(sizes):
    """start_of from Directory.antt, with 16 KiB pages and a 16 KiB header page."""
    s = {'pointers': HEADER}
    s['rodata'] = s['pointers'] + in_pages(sizes['pointers'])
    s['text'] = s['rodata'] + in_pages(sizes['rodata'])
    s['data'] = s['text'] + in_pages(sizes['text'])
    s['bss'] = s['data'] + in_pages(sizes['data'])
    s['tables'] = s['bss'] + in_pages(sizes['bss'])
    s['locals'] = s['tables'] + in_pages(0)
    s['end'] = s['locals'] + in_pages(sizes['locals'])
    return s

MSG = b'hello\n'
WRITE_SLOT = 0      # data+0: pointer to write() (filled by the C stub in (b), by dyld bind in (a)-import)
MSG_SLOT = 8        # data+8: image-relative pointer to MSG, filled in by the code's own pointer loop
FORTY = 16          # data+16: u32 40

def program(kind):
    sizes = {'pointers': 24, 'rodata': len(MSG), 'text': 256, 'data': 24, 'bss': 16, 'locals': 16}
    if os.environ.get('P11_BIG'):   # stage-1-sized sections: checks adrp range, ld/codesign scale, zerofill
        M = 1 << 20
        sizes.update(rodata=2 * M, text=24 * M, data=4 * M, bss=256 * M, locals=1 * M)
    L = layout(sizes)
    a = Asm(L['text'])
    if kind == 'exit42':
        a.emit(movz_w(0, 42), RET)
    else:
        a.emit(STP_FP_LR, MOV_FP_SP)
        # FillsInPointers: x11 = load address, x12..x13 = the pointer table
        a.emit(adrp(11, a.pc, 0))                 # offset 0 is page-aligned
        a.addr(12, L['pointers'])
        a.addr(13, L['pointers'] + sizes['pointers'])
        loop = a.pc
        a.emit(cmp_reg(12, 13))
        bexit = len(a.words); a.emit(0)
        a.emit(ldr_x(9, 12, 0), ldr_x(10, 12, 16), add_reg(9, 9, 11), add_reg(10, 10, 11),
               str_x(10, 9, 0), add_imm(12, 12, 24))
        a.emit(b(loop - a.pc))
        a.words[bexit] = b_cond(EQ, a.pc - (L['text'] + 4 * bexit))
        # write(1, MSG, 6)
        a.emit(adrp(9, a.pc, L['data']))
        a.emit(ldr_x(1, 9, MSG_SLOT), movz_x(0, 1), movz_x(2, len(MSG)))
        if kind == 'data-svc':
            a.emit(movz_x(16, 4), SVC80)          # SYS_write, raw Darwin syscall
        else:
            a.emit(adrp(9, a.pc, L['data']))
            a.emit(ldr_x(16, 9, WRITE_SLOT), blr(16))
        # w0 = data[16] (40) + bss[0] (0) + 2, after a round trip through the last word of locals
        a.emit(adrp(9, a.pc, L['data']), ldr_w(0, 9, FORTY))
        a.emit(adrp(9, a.pc, L['bss']), ldr_w(10, 9, L['bss'] & 0xFFF), add_w_reg(0, 0, 10))
        a.emit(movz_w(10, 2), add_w_reg(0, 0, 10))
        last = L['end'] - 4
        a.emit(adrp(9, a.pc, last), str_w(0, 9, last & 0xFFF), movz_w(0, 0), ldr_w(0, 9, last & 0xFFF))
        a.emit(LDP_FP_LR, RET)
    code = a.bytes()
    assert len(code) <= sizes['text']
    img = bytearray(L['bss'])                     # the file part: [0, bss)
    # pointer table: (where, 8 = R_X86_64_RELATIVE, target), image-relative, 24 bytes each
    img[L['pointers']:L['pointers'] + 24] = struct.pack('<QQQ', L['data'] + MSG_SLOT, 8, L['rodata'])
    img[L['rodata']:L['rodata'] + len(MSG)] = MSG
    img[L['text']:L['text'] + len(code)] = code
    img[L['data'] + FORTY:L['data'] + FORTY + 4] = struct.pack('<I', 40)
    return L, sizes, bytes(img), L['text']        # entry = text start

# ---------------------------------------------------------------- (a) hand-made Mach-O
BASE = 0x100000000
def cstr(s, n): return s.encode().ljust(n, b'\0')
def seg(name, vmaddr, vmsize, fileoff, filesize, prot, sects=()):
    body = struct.pack('<II16sQQQQiiII', 0x19, 72 + 80 * len(sects), cstr(name, 16), vmaddr, vmsize,
                       fileoff, filesize, prot, prot, len(sects), 0)
    return body + b''.join(sects)
def sect(name, segname, addr, size, offset, align, flags):
    return struct.pack('<16s16sQQIIIIIIII', cstr(name, 16), cstr(segname, 16), addr, size, offset,
                       align, 0, 0, flags, 0, 0, 0)
def pad8(b): return b + b'\0' * (-len(b) % 8)

def chained_fixups(nsegs, import_write, data_seg_index, data_vmoff, data_pages):
    hdr_size = 28
    starts_off = 32                                   # keep 8-aligned
    # dyld_chained_starts_in_image + one dyld_chained_starts_in_segment for __DATA if binding
    seg_info = b''
    offsets = [0] * nsegs
    if import_write:
        page_starts = [WRITE_SLOT] + [0xFFFF] * (data_pages - 1)
        seg_struct = struct.pack('<IHHQIH', 0, PAGE, 6, data_vmoff, 0, data_pages)   # PTR_64_OFFSET
        seg_struct += struct.pack('<%dH' % data_pages, *page_starts)
        seg_struct = struct.pack('<I', len(seg_struct)) + seg_struct[4:]
        image_hdr_len = 4 + 4 * nsegs
        image_hdr_len += -image_hdr_len % 8
        offsets[data_seg_index] = image_hdr_len
        seg_info = seg_struct
    starts = struct.pack('<I%dI' % nsegs, nsegs, *offsets)
    starts = pad8(starts) + seg_info
    starts = pad8(starts)
    imports_off = starts_off + len(starts)
    if import_write:
        imports = struct.pack('<I', 1 | (0 << 8) | (0 << 9))      # libSystem (ordinal 1), name at 0
        symbols = b'_write\0'
    else:
        imports, symbols = b'', b''
    symbols_off = imports_off + len(imports)
    header = struct.pack('<IIIIIII', 0, starts_off, imports_off, symbols_off,
                         1 if import_write else 0, 1, 0)
    blob = header.ljust(starts_off, b'\0') + starts + imports + symbols
    return pad8(blob)

def pack_a(L, sizes, img, entry, import_write=False):
    img = bytearray(img)
    if import_write:   # bind entry in data slot 0: dyld_chained_ptr_64_bind{ordinal 0, next 0, bind 1}
        img[L['data'] + WRITE_SLOT:L['data'] + WRITE_SLOT + 8] = struct.pack('<Q', 1 << 63)
    data_vmsize = L['end'] - L['data']
    data_pages = (L['bss'] - L['data']) // PAGE   # page_count is u16: cover only the file part, not bss
    fix = chained_fixups(4, import_write, 2, L['data'], data_pages)
    linkedit_off = L['bss']                       # file ends with data's file part
    linkedit = fix.ljust(-(-len(fix) // 16) * 16, b'\0')
    cmds = [
        seg('__PAGEZERO', 0, BASE, 0, 0, 0),
        seg('__TEXT', BASE, L['data'], 0, L['data'], 5, [
            sect('__const', '__TEXT', BASE + L['rodata'], sizes['rodata'], L['rodata'], 4, 0),
            sect('__text', '__TEXT', BASE + L['text'], sizes['text'], L['text'], 2, 0x80000400),
        ]),
        seg('__DATA', BASE + L['data'], data_vmsize, L['data'], L['bss'] - L['data'], 3, [
            sect('__data', '__DATA', BASE + L['data'], sizes['data'], L['data'], 4, 0),
            sect('__bss', '__DATA', BASE + L['bss'], L['end'] - L['bss'], 0, 4, 1),   # S_ZEROFILL
        ]),
        seg('__LINKEDIT', BASE + L['end'], -(-len(linkedit) // PAGE) * PAGE, linkedit_off, len(linkedit), 1),
        pad8(struct.pack('<III', 0xE, 0, 12) + b'/usr/lib/dyld\0'),
        pad8(struct.pack('<IIIIII', 0xC, 0, 24, 2, 0x05470000, 0x00010000) + b'/usr/lib/libSystem.B.dylib\0'),
        struct.pack('<IIII', 0x80000034, 16, linkedit_off, len(fix)),
        struct.pack('<IIIIII', 0x32, 24, 1, 0x000E0000, 0x001A0000, 0),   # macOS, minos 14.0, sdk 26.0
        struct.pack('<IIQQ', 0x80000028, 24, entry, 0),
        # dyld on macOS 26 refuses a main executable without LC_UUID ("missing LC_UUID load command")
        struct.pack('<II', 0x1B, 24) + hashlib.md5(bytes(img) + linkedit).digest(),
    ]
    # fill in cmdsize for the padded variable-length commands
    cmds = [c[:4] + struct.pack('<I', len(c)) + c[8:] if struct.unpack('<I', c[4:8])[0] == 0 else c for c in cmds]
    body = b''.join(cmds)
    header = struct.pack('<IiiIIIII', 0xFEEDFACF, 0x0100000C, 0, 2, len(cmds), len(body),
                         0x1 | 0x4 | 0x80 | 0x200000, 0)
    hp = header + body
    assert len(hp) <= L['pointers']
    img[0:len(hp)] = hp
    return bytes(img) + linkedit

# ---------------------------------------------------------------- (b) blobs for ld
def emit_b(L, sizes, img, entry, outdir):
    os.makedirs(outdir, exist_ok=True)
    # (b) has no Mach-O header in page 0, so page 0 carries a small image header for the stub:
    # magic, entry, data, bss, end (all image offsets, u64 little-endian)
    hdr = b'RATTLEA6' + struct.pack('<QQQQ', entry, L['data'], L['bss'], L['end'])
    img = hdr + img[len(hdr):]
    open(os.path.join(outdir, 'text.bin'), 'wb').write(img[:L['data']])
    open(os.path.join(outdir, 'data.bin'), 'wb').write(img[L['data']:L['bss']])
    with open(os.path.join(outdir, 'layout.h'), 'w') as f:
        for k, v in L.items(): f.write('#define IMG_%s 0x%x\n' % (k.upper(), v))
        f.write('#define IMG_ENTRY 0x%x\n#define WRITE_SLOT %d\n' % (entry, WRITE_SLOT))
    with open(os.path.join(outdir, 'layout.mk'), 'w') as f:
        for k, v in L.items(): f.write('%s=0x%x\n' % (k.upper(), v))

if __name__ == '__main__':
    mode, prog, out = sys.argv[1:4]
    L, sizes, img, entry = program('data-call' if prog == 'data-call-import' else prog)
    if mode == 'a':
        open(out, 'wb').write(pack_a(L, sizes, img, entry, import_write=(prog == 'data-call-import')))
        os.chmod(out, 0o755)
    else:
        emit_b(L, sizes, img, entry, out)
    print(' '.join('%s=0x%x' % kv for kv in L.items()))
