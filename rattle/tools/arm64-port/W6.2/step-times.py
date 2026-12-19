#!/usr/bin/env python3
# step-times.py WORK [WORK...] > times: one line per stage0 step: NAME SECONDS SOURCE.
# SECONDS is the step's own wall time: the `real` line that TIME=/usr/bin/time -l leaves in NAME.log,
# else the mtimes (src/StepNAME.antt is written just before antt starts, NAME when it ends). Syntax
# steps' logs are overwritten by `antt check`, so they get evaluation + check from mtimes. Later WORKs
# fill only the names that earlier ones lack (a WORK cloned from a base keeps the base's files).
# Reads only.
import os, re, sys
times = {}
real = re.compile(r'^\s*([0-9.]+) real ')
for work in sys.argv[1:]:
    src = os.path.join(work, 'src')
    for f in os.listdir(work):
        if not f.endswith('.log'):
            continue
        name = f[:-4]
        if name in times or not os.path.exists(os.path.join(work, name)):
            continue
        t, how = None, None
        try:
            with open(os.path.join(work, f), errors='replace') as h:
                for line in h:
                    m = real.match(line)
                    if m:
                        t, how = float(m.group(1)), 'time'
                        break
        except OSError:
            pass
        step = os.path.join(src, 'Step' + name + '.antt')
        if t is None and os.path.exists(step):
            t = os.path.getmtime(os.path.join(work, name)) - os.path.getmtime(step)
            how = 'mtime'
            if name.startswith('Syntax'):
                mod = os.path.join(src, name + '.antt')
                if os.path.exists(mod):
                    t += max(0.0, os.path.getmtime(os.path.join(work, f)) - os.path.getmtime(mod))
        if t is not None and t >= 0:
            times[name] = (t, how)
for name in sorted(times):
    print(name, '%.1f' % times[name][0], times[name][1])
