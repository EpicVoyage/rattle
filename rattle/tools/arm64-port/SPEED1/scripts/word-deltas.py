"""word-deltas.py A.o B.o: the sections of two ELF objects, word by word: what differs, as little-endian u32 deltas."""
import collections, subprocess, sys
def sections(p):
    out, cur = {}, None
    for l in subprocess.run(['objdump', '-s', p], capture_output=True, text=True).stdout.splitlines():
        if l.startswith('Contents of section '): cur = l[20:].rstrip(':'); out[cur] = bytearray(); continue
        if cur and l.startswith(' '): out[cur] += bytes.fromhex(''.join(l[6:41].split()))
    return out
a, b = sections(sys.argv[1]), sections(sys.argv[2])
deltas = collections.Counter()
for n in a.keys() & b.keys():
    x, y = a[n], b[n]
    if len(x) != len(y): deltas[('size', n)] += 1; continue
    for i in range(0, len(x), 4):
        if x[i:i+4] != y[i:i+4]: deltas[(n.split('.')[1] if '.' in n[1:] else n, int.from_bytes(y[i:i+4], 'little') - int.from_bytes(x[i:i+4], 'little'))] += 1
print(sorted(set(a) ^ set(b)) and 'sections only in one: %d' % len(set(a) ^ set(b)) or 'same sections', dict(deltas))
