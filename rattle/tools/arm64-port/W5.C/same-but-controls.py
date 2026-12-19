#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""same-but-controls.py PROGRAM.dis OUT: the controls of same-but.py. From one disassembly it makes
mutants in OUT and checks each against the original: those that make an allowed edit must pass,
the others must fail. Exit 0 only if every control comes out as it must.
  same      the file itself                                           pass
  reload    an `ldr x6, [sp, #n]` right after `str x6, [sp, #n]` left out pass
  invert    `cbnz x6, +8; b T` made `cbz x6, T`                        pass
  other     an `ldr x6, [x1]` left out                                 fail
  call      an `ldr x6, [sp/x29 ...]` right after a `bl`/`blr` left out fail
  slot      an `ldr x6, [sp, #m]` right after `str x6, [sp, #n]`, m != n, left out fail
  target    one `b.ne`'s target moved by 4                              fail
  sense     `cbnz x6, +8; b T` made `cbnz x6, T` (not inverted)         fail
  fall      a `b X` that is fallen into, X not next, left out            fail
"""
import os, re, subprocess, sys

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
L = open(src).read().split('\n')

def ins(line):
    m = re.match(r'^\s*([0-9a-f]+):\s+(.*)$', line)
    return (int(m.group(1), 16), m.group(2)) if m else (None, None)

def first(pred):
    for n in range(1, len(L) - 1):
        if pred(n): return n
    raise SystemExit('no place for a control')

def text(n): return ins(L[n])[1] or ''
mutants = {'same': (True, L)}
k = first(lambda n: re.fullmatch(r'ldr\tx6, \[sp, #0x[0-9a-f]+\]', text(n)) and
          text(n - 1) == text(n).replace('ldr', 'str'))
mutants['reload'] = (True, L[:k] + L[k + 1:])
def over_b(n):
    a, t = ins(L[n])
    if not t or not t.startswith('cbnz\tx6, 0x'): return False
    return int(t.split('0x')[1].split()[0], 16) == a + 8 and re.match(r'b\t0x', text(n + 1))
k = first(over_b)
a = ins(L[k])[0]; T = text(k + 1).split('\t')[1].split()[0]
mutants['invert'] = (True, L[:k] + ['%x:     \tcbz\tx6, %s' % (a, T)] + L[k + 2:])
mutants['sense'] = (False, L[:k] + ['%x:     \tcbnz\tx6, %s' % (a, T)] + L[k + 2:])
k = first(lambda n: text(n) == 'ldr\tx6, [x1]')
mutants['other'] = (False, L[:k] + L[k + 1:])
k = first(lambda n: re.match(r'l(dr|dur)\tx6, \[(sp|x29)', text(n)) and re.match(r'blr?\t', text(n - 1)))
mutants['call'] = (False, L[:k] + L[k + 1:])
k = first(lambda n: re.fullmatch(r'ldr\tx6, \[sp, #0x[0-9a-f]+\]', text(n)) and
          re.fullmatch(r'str\tx6, \[sp, #0x[0-9a-f]+\]', text(n - 1)) and
          text(n - 1).split('#')[1] != text(n).split('#')[1])
mutants['slot'] = (False, L[:k] + L[k + 1:])
k = first(lambda n: re.match(r'b\.ne\t0x', text(n)))
m = re.search(r'0x([0-9a-f]+)', text(k))
mutants['target'] = (False, L[:k] + [L[k].replace(m.group(0), '0x%x' % (int(m.group(1), 16) + 4), 1)] + L[k + 1:])
def fallen(n):
    t, p = text(n), text(n - 1)
    if not re.match(r'b\t0x', t) or not p or p.startswith(('b\t', 'ret', 'br')): return False
    return int(t.split('0x')[1].split()[0], 16) != ins(L[n + 1])[0]
k = first(fallen)
mutants['fall'] = (False, L[:k] + L[k + 1:])

here = os.path.dirname(os.path.abspath(__file__))
status = 0
for name, (must_pass, lines) in mutants.items():
    path = os.path.join(out, name + '.dis')
    open(path, 'w').write('\n'.join(lines))
    r = subprocess.run([sys.executable, '-I', os.path.join(here, 'same-but.py'), src, path],
                       capture_output=True, text=True)
    ok = (r.returncode == 0) == must_pass
    status |= not ok
    print('%-7s %s: %s (%s)' % (name, 'must pass' if must_pass else 'must fail',
                                'as it must' if ok else 'WRONG', r.stdout.split('\n')[1]))
sys.exit(status)
