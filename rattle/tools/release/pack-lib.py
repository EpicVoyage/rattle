#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""pack-lib.py LAST_BUILD STORE OUT.tar.gz TOP RATTLE_SHA256 COMMIT COMPILER_SOURCE [RUNTIME]: packs the library bundle.

From a selfbuild STORE that tools/rattle-mac/build.sh filled while building a std program (LAST_BUILD is that
build's last-build.json), it takes the entries crates/NAME/KEY/ of core, os, access, global, alloc, heap and std
and the runtime's C half (RUNTIME, build.sh's mac-HASH/ folder: shim.o, threads.o; needed if STORE has several), and writes OUT.tar.gz with one folder TOP and a
MANIFEST.json (the rattle's sha256, the commit, the keys). Owner, mode, times and order are fixed, so the same
entries give the same bytes. build.sh --lib (or RATTLE_LIB) copies the entries back into a store."""
import gzip, io, json, os, sys, tarfile
last, store, out, top, rsha, commit, source = sys.argv[1:8]
keys = json.load(open(last))["keys"]
libs = ["core", "os", "access", "global", "alloc", "heap", "std"]
macs = sys.argv[8:9] or [d for d in os.listdir(store) if d.startswith("mac-")]
assert len(macs) == 1 and os.path.isfile(os.path.join(store, macs[0], "threads.o")), macs
files = []
for n in libs:
    d = os.path.join("crates", n, keys[n])
    files += [os.path.join(d, f) for f in sorted(os.listdir(os.path.join(store, d)))]
files += [os.path.join(macs[0], f) for f in sorted(os.listdir(os.path.join(store, macs[0])))]
manifest = json.dumps({"format": 1, "target": "aarch64-macos", "rattle_sha256": rsha, "commit": commit,
                       "compiler_source": source, "crates": {n: keys[n] for n in libs}, "runtime": macs[0]},
                      indent=1).encode() + b"\n"
def info(name, size):  # fixed owner, mode and time: the same inputs give the same bytes
    t = tarfile.TarInfo(top + "/" + name)
    t.size, t.mode, t.mtime, t.uname, t.gname = size, 0o644, 946684800, "root", "wheel"
    return t
raw = io.BytesIO()
with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as tar:
    tar.addfile(info("MANIFEST.json", len(manifest)), io.BytesIO(manifest))
    for f in files:
        data = open(os.path.join(store, f), "rb").read()
        if f.endswith("/meta.json"):
            # Preserve cache verification fields without exporting local paths
            # or per-run resource measurements. Leave the build store intact.
            meta = json.loads(data)
            for step in meta["steps"].values():
                for field in ("cmd", "maxrss", "sys", "user", "wall"):
                    step.pop(field, None)
            data = (json.dumps(meta, sort_keys=True, indent=1) + "\n").encode()
        tar.addfile(info(f, len(data)), io.BytesIO(data))
with open(out, "wb") as o, gzip.GzipFile(fileobj=o, mode="wb", compresslevel=9, mtime=0, filename="") as g:
    g.write(raw.getvalue())
print(len(raw.getvalue()), file=open(out + ".size", "w"))
