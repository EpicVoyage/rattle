#!/usr/bin/env python3
# measure.py TIMES WORK NEW_SUMS PLAN [PLAN...]: how much of the step time of WORK (a stage0 WORK made by
# stage0-cache.sh, whose `sums` is in its build order) each plan of stage0-cache2.sh PLAN=1 keeps, and an
# estimate for the next edit of the same crates once the WORK is in the plan's order (`steady`).
# TIMES is step-times.py's output. Syntax times above 600 s are mtimes of a cloned base, so they count as the
# median of the others. Reads only.
import os, re, sys, statistics
times_file, work, new_sums, plans = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
times = {}
for line in open(times_file):
    n, t, how = line.split()
    times[n] = float(t)
present = set(os.listdir(work))
times = {n: t for n, t in times.items() if n in present}
syn = [t for n, t in times.items() if n.startswith('Syntax') and t < 600]
median = statistics.median(syn) if syn else 3.0
for n in list(times):
    if n.startswith('Syntax') and times[n] >= 600:
        times[n] = median

def lines(path):
    front, crates = None, []
    for i, l in enumerate(open(path)):
        w = l.split()
        if i == 0:
            front = l; continue
        crates.append((w[1], w[2], w[3:-1], w[-1]))
    return front, crates
_, base = lines(os.path.join(work, 'sums'))
_, new = lines(new_sums)
bline = {c[0]: c for c in base}
fresh = {}
for c in new:
    fresh[c[0]] = bline.get(c[0]) == c and all(fresh.get(d, False) for d in c[2])
own_same = {c[0] for c in new if c[0] in bline and bline[c[0]][1] == c[1] and bline[c[0]][3] == c[3]}

# Steps by crate. A MIR batch belongs to the crate whose first item starts it.
starts = []
for name, *_ in base:
    with open(os.path.join(work, 'Crate_' + name), 'rb') as h:
        m = re.search(rb'count = ([0-9]+)', h.read(200))
    starts.append((int(m.group(1)), name))
starts.sort()
def crate_of_mir(i):
    owner = None
    for s, name in starts:
        if s <= i: owner = name
    return owner
kind_of = {}
crate_of = {}
for n in times:
    m = re.match(r'^(Syntax|Part)[0-9]+_(.+)$', n) or re.match(r'^(Crate|Imported)_(.+)$', n)
    if m:
        kind_of[n] = 'syntax' if m.group(1) == 'Syntax' else 'names'; crate_of[n] = m.group(2)
    elif re.match(r'^Mir[0-9]+$', n):
        kind_of[n] = 'mir'; crate_of[n] = crate_of_mir(int(n[3:]))
    elif re.match(r'^(Survey|Piece|Count)', n):
        kind_of[n] = 'assemble'
    elif n in ('Ends', 'BuiltIn', 'Definers', 'Main', 'Uncompiled'):
        kind_of[n] = 'whole'
kinds = ['syntax', 'names', 'mir', 'whole', 'assemble']
total = {k: sum(t for n, t in times.items() if kind_of.get(n) == k) for k in kinds}
count = {k: sum(1 for n in times if kind_of.get(n) == k) for k in kinds}
grand = sum(total.values())
def show(label, kept):
    ks = {k: sum(times[n] for n in kept if kind_of.get(n) == k) for k in kinds}
    kc = {k: sum(1 for n in kept if kind_of.get(n) == k) for k in kinds}
    s = sum(ks.values())
    print('%-22s kept %6.0f s of %6.0f (%4.1f%%); redo %6.0f s |' % (label, s, grand, 100 * s / grand, grand - s)
          + ' '.join('%s %d/%d' % (k, kc[k], count[k]) for k in ['syntax', 'names', 'mir']))
print('steps: ' + ', '.join('%s %d steps %.0f s' % (k, count[k], total[k]) for k in kinds)
      + '; syntax median %.1f s' % median)
for plan in plans:
    words = [l.split() for l in open(plan)]
    if words and words[0][0] in ('same', 'front'):
        print(plan, words[0][0]); continue
    drop = {w[1] for w in words if w[0] == 'drop'}
    order = [w[1] for w in words if w[0] == 'order']
    kept = [n for n in times if n in kind_of and kind_of[n] not in ('whole', 'assemble') and n not in drop]
    show(os.path.basename(plan), kept)
    if os.path.basename(plan).startswith('prefix'):
        continue
    # The next edit of the same crates, on a WORK in this order: the fresh crates before the first that isn't.
    prefix = []
    for name in order:
        if not fresh.get(name): break
        prefix.append(name)
    prefix = set(prefix)
    kept = [n for n in times if kind_of.get(n) in ('names', 'mir') and crate_of[n] in prefix] + \
           [n for n in times if kind_of.get(n) == 'syntax' and crate_of[n] in own_same]
    show('  steady (estimate)', kept)
    print('  steady prefix %d crates; redone: %s' % (len(prefix), ' '.join(n for n in order if n not in prefix)))
