#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# profile.py SAMPLE.txt DISASM: self samples per Rattle function (from /usr/bin/sample's call tree),
# functions found by their prologue (sub x16, sp, ... ; cmp x16, x27) in llvm-objdump -D output.
import re, sys, bisect, collections
sample, dis = sys.argv[1], sys.argv[2]
lines = open(dis).read().split('\n')
addr_re = re.compile(r'^\s*([0-9a-f]+):\s+(.*)$')
insns = []
for l in lines:
    m = addr_re.match(l)
    if m: insns.append((int(m.group(1), 16), m.group(2).strip()))
starts = []
for i in range(len(insns) - 1):
    a, t = insns[i]
    if re.match(r'sub\s+x16, sp, #', t) and insns[i+1][1].startswith('cmp\tx16, x27') or \
       (re.match(r'(sub|mov)\s+x16, sp', t) and 'x27' in insns[i+1][1]):
        starts.append(a)
starts.sort()
# self counts from the tree: count of a node minus its children's.
node_re = re.compile(r'^([ +!:|]*)(\d+) .*load address 0x([0-9a-f]+) \+ 0x([0-9a-f]+)')
stack = []  # (depth, count, addr, childsum)
selfc = collections.Counter()
def pop_to(depth):
    while stack and stack[-1][0] >= depth:
        d, c, a, cs = stack.pop()
        selfc[a] += c - cs[0]
in_graph = False
for l in open(sample):
    if l.startswith('Call graph:'): in_graph = True; continue
    if in_graph and l.strip() == '': break
    m = node_re.match(l)
    if not m: continue
    depth = len(m.group(1)); c = int(m.group(2)); off = int(m.group(4), 16)
    a = 0x110000000 + off - 0x10000000
    pop_to(depth)
    if stack: stack[-1][3][0] += c
    stack.append((depth, c, a, [0]))
pop_to(-1)
total = sum(selfc.values())
byf = collections.Counter(); size = {}
for a, c in selfc.items():
    i = bisect.bisect_right(starts, a) - 1
    f = starts[i] if i >= 0 else 0
    byf[f] += c
print('total self samples', total, 'functions found', len(starts))
for f, c in byf.most_common(int(sys.argv[3]) if len(sys.argv) > 3 else 25):
    i = bisect.bisect_right(starts, f)
    end = starts[i] if i < len(starts) else 0
    print('%6d %5.1f%%  0x%x  (%d bytes)' % (c, 100.0 * c / total, f - 0x110000000, end - f))
