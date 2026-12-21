# SPDX-License-Identifier: Apache-2.0
"""Check the proof driver's refusal paths using a tiny crate without std."""
import os
from pathlib import Path
import signal
import subprocess as sp
import tempfile

from check import BIN, ROOT, LIB, FIX, interrupt, stop

os.nice(10)
signal.signal(signal.SIGTERM, interrupt)
proof = (FIX / "mylib/proofs/Lib.antt").read_text()
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    source = work / "lib.rt"
    answers = work / "Lib.antt"
    command = ["/opt/homebrew/bin/bash", ROOT / "tools/prove/rattle-prove",
               "--rattle", BIN, "--source", os.environ.get("RATTLE_PROVE_SOURCE", ROOT),
               "--threads", "1", "--work", work / "proof", "--target", "aarch64-macos",
               "--prove-only", "--proof", f"mylib/Lib.antt={answers}", f"mylib={source}"]
    for name, code, terms, diagnostic in [
        ("valid", LIB, proof, ""),
        ("false ensures", LIB.replace("result ≤ 42", "result < 5"), proof, "goal does not follow"),
        ("invalid proof", LIB, proof.replace("grind_qf", "missing_evidence"), "missing_evidence"),
        ("restored", LIB, proof, ""),
    ]:
        source.write_text(code)
        answers.write_text(terms)
        with sp.Popen(command, start_new_session=True, stdout=sp.PIPE, stderr=sp.STDOUT,
                      text=True, stdin=sp.DEVNULL) as p:
            try:
                output = p.communicate(timeout=600)[0]
            finally:
                stop(p)
        if p.returncode != int(bool(diagnostic)) or diagnostic not in output:
            raise RuntimeError(f"{name}: {output[-2000:]}")
        if diagnostic and ("the theorem step of mylib failed" not in output
                           or (work / "proof/mylib.done").exists()):
            raise RuntimeError(f"unexpected proof state: {output[-2000:]}")
        print(f"{name} passed", flush=True)
