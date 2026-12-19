"""D2: start a Coder container (cold start, timed), measure decode speed, smoke-test the regex and the
test prompt.

    MODAL_PROFILE=rattle /Volumes/StorSSD/modal-venv/bin/python session.py info  [qwen|oss]
    MODAL_PROFILE=rattle /Volumes/StorSSD/modal-venv/bin/python session.py bench [qwen|oss] [1,16,64,128,160]
    MODAL_PROFILE=rattle /Volumes/StorSSD/modal-venv/bin/python session.py smoke [qwen|oss]
"""

import json
import os
import pathlib
import sys
import time

import loop
import prompt as P
import task as T

HERE = pathlib.Path(__file__).resolve().parent


def main():
    what = sys.argv[1]
    model = sys.argv[2] if len(sys.argv) > 2 else "qwen"
    pfx = os.environ.get("PFX", "") + model + "-"
    coder = loop.coder_for(model)
    task = T.default_task()
    pr = P.Prompts(task, P.fmt_for("harmony" if model == "oss" else "chatml"))
    t0 = time.time()
    if what == "info":
        r = coder.info.remote()
        wall = time.time() - t0
        loop.ledger(pfx + "session", "cold start (info)", wall, f"startup_s={r.get('startup_s')}")
    elif what == "bench":
        widths = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "1,16,64,128,160").split(",")]
        r = coder.bench.remote(pr.prefix, pr.body("KvMap::merge"), widths, 256)
        wall = time.time() - t0
        loop.ledger(pfx + "bench", "decode speed", wall)
    elif what == "smoke":
        mt = 6000 if model == "oss" else 1500
        base = {"max_new_tokens": mt, "temperature": 0.0}
        if model == "oss":
            base["skip_special_tokens"] = False
        ps = [dict(base, regex=P.body_regex()), dict(base), dict(base, regex=P.body_regex()), dict(base)]
        conts = [pr.body("KvMap::get"), pr.body("KvMap::get"), pr.body("KvMap::merge"), pr.tests("push_decimal", 4)]
        if model == "oss":  # no regex: it would also constrain the analysis channel
            ps, conts = [dict(base)] * 3, conts[1:]
        r = coder.gen.remote([pr.prefix + c for c in conts], ps)
        wall = time.time() - t0
        loop.ledger(pfx + "smoke", "regex + tests smoke", wall)
    else:
        sys.exit("info|bench|smoke")
    r["mac_wall_s"] = round(wall, 1)
    out = HERE / f"{pfx}{what}.json"
    out.write_text(json.dumps(r, indent=1))
    print(json.dumps(r, indent=1)[:6000])


if __name__ == "__main__":
    main()
