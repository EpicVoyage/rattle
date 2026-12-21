# SPDX-License-Identifier: Apache-2.0
"""Repack a trusted native library archive with different host measurements."""
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    with tarfile.open(sys.argv[1]) as archive:
        archive.extractall(root, filter="data")
    store, = root.iterdir()
    manifest = json.loads((store/"MANIFEST.json").read_bytes())
    last = root/"last.json"
    last.write_text(json.dumps({"keys": manifest["crates"]}))
    cmd = [sys.executable, Path(__file__).with_name("pack-lib.py"), last, store]
    args = [store.name, manifest["rattle_sha256"], manifest["commit"],
            manifest["compiler_source"], manifest["runtime"]]

    def pack(name):
        out = root/name
        subprocess.run([*cmd, out, *args], check=True)
        return out.read_bytes()

    first = pack("first.tar.gz")
    for path in (store/"crates").glob("*/*/meta.json"):
        record = json.loads(path.read_bytes())
        for step in record["steps"].values():
            step.update(cmd=["/private/build/path"], wall=1, user=2, sys=3, maxrss=4)
        path.write_text(json.dumps(record))
    if pack("second.tar.gz") != first:
        raise SystemExit("host measurements changed the library archive")
    record["steps"]["object"]["sha256"] = "0" * 64
    path.write_text(json.dumps(record))
    if pack("third.tar.gz") == first:
        raise SystemExit("object hash was lost")
    print("Identical across host measurements, sensitive to object hashes")
