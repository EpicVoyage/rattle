#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""same-but.py OLD.dis NEW.dis: checks that NEW's code is OLD's with only W5.C's second round of edits.

OLD and NEW are `objdump -D --no-show-raw-insn` of the same program built by stage0 with two
backend-a64 versions. It walks both in step and allows exactly these differences:
  reload: an `ldr`/`ldur x6, [P]` (P at sp or x29) of OLD that NEW leaves out, where x6 holds the
          word at P already: since OLD's last `str`/`stur x6, [P]` no instruction wrote x6, stored
          anything, branched or was a branch target, and the load is no branch target itself;
  zero:   OLD's `mov x6, #0x0`, at most two instructions that do not touch x6 (those that put the
          address in x16), then `strX w6|x6, [Q]`, where NEW has the same with `strX wzr|xzr, [Q]`;
  invert: OLD's conditional branch over one `b T` (and over unconditional branches after it, which
          nothing falls into), where NEW has the inverted conditional branch to T's place;
  drop:   unconditional branches of OLD that NEW leaves out: the first may be fallen into only if
          it goes to the place where NEW falls through; the others are fallen into from none.
Every branch of NEW has to go where OLD's went, after following unconditional branches in each
(`canon`), so a jump to a left-out `b` counts as a jump to where that `b` went. Immediates of
`mov`/`movk` into x17 and of `adrp` may differ (item offsets move when the code shrinks). It prints
the counts and the first mismatches, and exits 1 on any mismatch.
"""
import re, sys

def parse(path):
    """(address, text, is_code): code is the shim's __TEXT,__text and the image's
    __RATTLE_TEXT,__image from its first function's prologue on (the image's data comes first)."""
    out, section, seen_prologue = [], '', False
    for line in open(path):
        if line.startswith('Disassembly of section'):
            section = line.split()[-1].rstrip(':')
            continue
        m = re.match(r'^\s*([0-9a-f]+):\s+(.*)$', line)
        if m:
            text = re.sub(r' <[^>]*>', '', re.sub(r'\s+', ' ', m.group(2).split(';')[0].strip()))
            if section == '__RATTLE_TEXT,__image' and text.startswith('sub x16, sp, #'):
                seen_prologue = True
            code = section == '__TEXT,__text' or (section == '__RATTLE_TEXT,__image' and seen_prologue)
            out.append((int(m.group(1), 16), text, code))
    return out

# The padding between functions (`udf #0x0`, so that each starts 16-aligned) changes with their
# sizes; it is left out of both (and counted).
raw_old, raw_new = parse(sys.argv[1]), parse(sys.argv[2])
old = [x for x in raw_old if x[1] != 'udf #0x0']
new = [x for x in raw_new if x[1] != 'udf #0x0']
padding = (len(raw_old) - len(old), len(raw_new) - len(new))
oat = {x[0]: k for k, x in enumerate(old)}
nat = {x[0]: k for k, x in enumerate(new)}
COND = re.compile(r'^(cbz|cbnz|tbz|tbnz|b\.\w+) (.*?),? ?0x([0-9a-f]+)$')
UNCOND = re.compile(r'^b 0x([0-9a-f]+)$')
INVERSE = {'cbz': 'cbnz', 'tbz': 'tbnz', 'b.eq': 'b.ne', 'b.lo': 'b.hs', 'b.mi': 'b.pl',
           'b.vs': 'b.vc', 'b.hi': 'b.ls', 'b.ge': 'b.lt', 'b.gt': 'b.le'}
INVERSE.update({v: k for k, v in list(INVERSE.items())})

def branch(text):
    m = UNCOND.match(text)
    if m: return ('b', '', int(m.group(1), 16))
    m = COND.match(text)
    if m: return (m.group(1), m.group(2).rstrip(','), int(m.group(3), 16))
    return None

def canon(code, at, address):
    for _ in range(64):
        k = at.get(address)
        if k is None: return address
        m = UNCOND.match(code[k][1])
        if not m: return address
        address = int(m.group(1), 16)
    return address

old_targets = set()
for _, x, code in old:
    b = branch(x) if code else None
    if b: old_targets.add(b[2]); old_targets.add(canon(old, oat, b[2]))

def norm(s):
    s = re.sub(r'^adrp (x\d+), 0x[0-9a-f]+', r'adrp \1, ADDR', s)
    return re.sub(r'^(mov|movk) x17, #0x[0-9a-f]+', r'\1 x17, #IMM', s)

def falls(text):  # whether the next instruction can be reached by falling through this one
    return not (UNCOND.match(text) or text.startswith(('ret', 'br ', 'udf')))

def writes(text):
    m = re.match(r'^(\w+(?:\.\w+)?) ([wx]\d+|sp)', text)
    if not m or m.group(1).startswith(('str', 'stur', 'stp', 'cmp', 'cmn', 'tst', 'ret', 'br', 'blr', 'cb', 'tb')):
        return None
    return m.group(2)

STORE6 = re.compile(r'^(?:str|stur) x6, (\[(?:sp|x29)(?:, #-?0x[0-9a-f]+)?\])$')
LOAD6 = re.compile(r'^(?:ldr|ldur) x6, (\[(?:sp|x29)(?:, #-?0x[0-9a-f]+)?\])$')
mismatches = []
counts = {'same': 0, 'branches': 0, 'reload': 0, 'zero': 0, 'invert': 0, 'drop': 0}
amap = {}      # old address -> new address of the same instruction
pending = []   # (where, old target, new target): canon of both must be the same place
holds = None   # the place whose 64-bit word x6 holds, in OLD
i = j = 0
while i < len(old) and j < len(new):
    (oa, ot, ocode), (na, nt, ncode) = old[i], new[j]
    if oa in old_targets: holds = None
    ob, nb = (branch(ot), branch(nt)) if ocode and ncode else (None, None)
    if ob and nb and ob[0] == nb[0] and ob[1] == nb[1]:
        amap[oa] = na; pending.append((na, ob[2], nb[2])); counts['branches'] += 1
        i += 1; j += 1; holds = None; continue
    if not ocode and not ncode:  # data: a word that reads as a branch moves with its section
        rel = lambda a, t: re.sub(r'0x([0-9a-f]+)$', lambda m: 'PC%+d' % (int(m.group(1), 16) - a), t) \
            if branch(t) or t.startswith(('bl ', 'adr ', 'adrp ', 'ldr ')) else t
        if rel(oa, ot) == rel(na, nt):
            amap[oa] = na; counts['same'] += 1; i += 1; j += 1; continue
    if not ob and norm(ot) == norm(nt) and ocode == ncode:
        amap[oa] = na; counts['same'] += 1
        m = STORE6.match(ot)
        if m: holds = m.group(1).replace('stur', 'str')
        elif ot.startswith(('str', 'stur', 'stp', 'bl', 'br', 'ret')) or writes(ot) in ('x6', 'w6', 'sp', 'x29'):
            holds = None
        i += 1; j += 1; continue
    # zero: `mov x6, #0x0`, then what puts the address in x16 (the same in both), then the store
    if ot == 'mov x6, #0x0':
        done = False
        for gap in range(0, 3):
            if i + 1 + gap >= len(old) or j + gap >= len(new): break
            between = [old[i + 1 + g][1] for g in range(gap)]
            if between != [new[j + g][1] for g in range(gap)] or \
               any(writes(x) in ('x6', 'w6') or branch(x) for x in between) or \
               any(old[i + 1 + g][0] in old_targets for g in range(gap + 1)):
                break
            m = re.match(r'^((?:str|stur)(?:b|h|)) ([wx])6, (\[.*\])$', old[i + 1 + gap][1])
            if m and new[j + gap][1] == '%s %szr, %s' % (m.group(1), m.group(2), m.group(3)):
                for g in range(gap + 1): amap[old[i + 1 + g][0]] = new[j + g][0]
                amap[oa] = na
                counts['zero'] += 1; i += gap + 2; j += gap + 1; holds = None; done = True
                break
        if done: continue
    # reload
    m = LOAD6.match(ot)
    if m and holds is not None and m.group(1) == holds and oa not in old_targets:
        counts['reload'] += 1; i += 1; continue
    # invert: old `CB A; b T; [b ...]; A:` -> new `CB' T`
    if ob and ob[0] != 'b' and nb and nb[0] == INVERSE.get(ob[0]) and ob[1] == nb[1] and \
       i + 1 < len(old) and UNCOND.match(old[i + 1][1]):
        k = i + 2
        while k < len(old) and UNCOND.match(old[k][1]) and old[k][0] not in old_targets: k += 1
        after = old[k][0] if k < len(old) else None
        if ob[2] == after:
            amap[oa] = na
            pending.append((na, branch(old[i + 1][1])[2], nb[2]))
            # where NEW falls through is where OLD's conditional branch went
            fall = new[j + 1][0] if j + 1 < len(new) else na + 4
            pending.append((fall, ob[2], fall))
            counts['invert'] += 1; i = k; j += 1; holds = None; continue
    # drop
    if ob and ob[0] == 'b':
        if i > 0 and falls(old[i - 1][1]):
            pending.append((na, ob[2], na))
        k = i + 1
        while k < len(old) and UNCOND.match(old[k][1]): k += 1
        counts['drop'] += k - i; i = k; holds = None; continue
    mismatches.append('old %x: %-40s new %x: %s (x6 holds %s)' % (oa, ot, na, nt, holds))
    if len(mismatches) > 20: break
    i += 1; j += 1; holds = None

for where, ot, nt in pending:
    want = amap.get(canon(old, oat, ot))
    got = canon(new, nat, nt)
    if want is None:
        if canon(old, oat, ot) in oat:
            mismatches.append('at new %x: old target %x has no place in new' % (where, ot))
    elif want != got:
        mismatches.append('at new %x: goes to %x (canon %x), but old went to the place of new %x'
                          % (where, nt, got, want))
    if len(mismatches) > 40: break
left = (len(old) - i, len(new) - j)
print('old %d instructions, new %d (and udf #0 padding: %d, %d); %s' % (len(old), len(new), padding[0], padding[1], counts))
print('mismatches', len(mismatches))
for x in mismatches[:25]: print('  ' + x)
if left != (0, 0): print('left over at the end (old, new):', left)
sys.exit(1 if mismatches or left != (0, 0) else 0)
