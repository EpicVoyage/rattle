#!/usr/bin/env python3
# edit.py FILE OLD NEW [COUNT]: replace exactly COUNT (default 1) occurrences, through symbolic links.
import os, sys
path, old, new = sys.argv[1], sys.argv[2], sys.argv[3]
count = int(sys.argv[4]) if len(sys.argv) > 4 else 1
p = os.path.realpath(path)
s = open(p).read()
n = s.count(old)
if n != count:
    sys.exit(f"{path}: {n} occurrences of {old!r}, want {count}")
open(p, 'w').write(s.replace(old, new))
