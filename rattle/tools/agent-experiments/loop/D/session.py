"""Arm D: start the Coder container (cold start, timed) and measure decode speed.

    MODAL_PROFILE=rattle /Volumes/StorSSD/modal-venv/bin/python session.py info    # cold start + versions
    MODAL_PROFILE=rattle /Volumes/StorSSD/modal-venv/bin/python session.py bench   # batch vs single stream
    MODAL_PROFILE=rattle /Volumes/StorSSD/modal-venv/bin/python session.py smoke   # a 2-branch fork
"""

import json
import os
import pathlib
import sys
import time

import modal

import loop
import prompt as P

HERE = pathlib.Path(__file__).resolve().parent


def main():
    what = sys.argv[1]
    coder = modal.Cls.from_name("rattle-exp1-armD", "Coder")()
    t0 = time.time()
    if what == "info":
        r = coder.info.remote()
        wall = time.time() - t0
        r["mac_wall_s"] = round(wall, 1)
        loop.ledger(os.environ.get("PFX", "") + "session", "cold start (info)", wall, f"startup_s={r['startup_s']}")
    elif what == "bench":
        widths = [int(x) for x in (sys.argv[2] if len(sys.argv) > 2 else "1,4,16,48").split(",")]
        r = coder.bench.remote(P.build_prefix(), P.fork_suffix("KvMap::merge"), widths, 256)
        wall = time.time() - t0
        r["mac_wall_s"] = round(wall, 1)
        loop.ledger(os.environ.get("PFX", "") + "bench", "decode speed + ttft", wall)
    elif what == "smoke":
        r = coder.branches.remote(P.build_prefix(), [P.fork_suffix("KvMap::len"), P.fork_suffix("resolve_tie")],
                                  max_tokens=200)
        wall = time.time() - t0
        r["mac_wall_s"] = round(wall, 1)
        loop.ledger("smoke", "2-branch fork test", wall)
    else:
        sys.exit("info|bench|smoke")
    out = HERE / f"{os.environ.get('PFX', '')}{what}.json"
    out.write_text(json.dumps(r, indent=1))
    print(json.dumps(r, indent=1))


if __name__ == "__main__":
    main()
