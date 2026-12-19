#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# mix.py DISASM START END...: instruction patterns in the Rattle functions that start at these image offsets.
import re, sys, collections
dis = sys.argv[1]
ranges = [(int(sys.argv[i], 16), int(sys.argv[i+1], 16)) for i in range(2, len(sys.argv), 2)]
addr_re = re.compile(r'^\s*([0-9a-f]+):\s+(.*)$')
ins = []
for l in open(dis):
    m = addr_re.match(l)
    if m:
        a = int(m.group(1), 16) - 0x110000000
        ins.append((a, re.sub(r'\s+', ' ', m.group(2).split(';')[0].strip())))
c = collections.Counter(); total = 0
for lo, hi in ranges:
    seq = [t for a, t in ins if lo <= a < hi]
    total += len(seq)
    for i, t in enumerate(seq):
        nxt = seq[i+1] if i + 1 < len(seq) else ''
        if re.match(r'sub x16, x29, #', t): c['sub x16,x29 (+ldr/str [x16])'] += 1
        if re.match(r'(stur|str) x6, \[x29, #-?0x[0-9a-f]+\]$', t):
            m = re.match(r'(?:stur|str) x6, (\[.*\])', t)
            if nxt == 'ldur x6, ' + m.group(1) or nxt == 'ldr x6, ' + m.group(1): c['store x6 then reload same'] += 1
        if t.startswith('b 0x'):
            c['b'] += 1
        if t.startswith('cmp x6, #0x0') and nxt.startswith('b.'): c['cmp #0 + b.cond'] += 1
        if t.startswith('cset'): c['cset'] += 1
        if t.startswith('mov x6, #'): c['mov x6,#imm'] += 1
        if re.match(r'(ldur|ldr|stur|str|ldrb|strb|ldurb|sturb|ldrh|ldurh|strh|sturh)\b', t): c['loads/stores (all)'] += 1
print('instructions', total)
for k, v in sorted(c.items(), key=lambda kv: -kv[1]): print('%7d %5.1f%%  %s' % (v, 100.0 * v / total, k))
