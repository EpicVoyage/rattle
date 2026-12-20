"""ar-members.py A.rlib B.rlib: compares two GNU ar archives member by member (BSD ar can't read the long names)."""
import hashlib, sys
def members(path):
    b = open(path, 'rb').read(); assert b[:8] == b'!<arch>\n'; i, names, out = 8, b'', {}
    while i < len(b):
        h = b[i:i + 60]; name = h[:16].decode().strip(); size = int(h[48:58]); data = b[i + 60:i + 60 + size]
        if name == '//': names = data
        elif name != '/':
            if name.startswith('/'): o = int(name[1:]); name = names[o:names.index(b'/\n', o)].decode()
            out[name.rstrip('/')] = data
        i += 60 + size + (size & 1)
    return out
a, b = members(sys.argv[1]), members(sys.argv[2])
for n in sorted(set(a) | set(b)):
    x, y = a.get(n), b.get(n)
    print('same  ' if x == y else 'DIFFER', n, len(x or b''), hashlib.sha256(x or b'').hexdigest()[:16], hashlib.sha256(y or b'').hexdigest()[:16])
