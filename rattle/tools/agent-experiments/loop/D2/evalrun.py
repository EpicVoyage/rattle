"""Score finished runs with the task's eval.sh (EVAL_TARGET=x86), one at a time (a mkdir lock), and
add the result to each run's summary.json. Usable in the background while a session goes on.

    python evalrun.py RUN...
"""
import json, os, pathlib, sys, time
import loop, task as T

HERE = pathlib.Path(__file__).resolve().parent
LOCK = HERE / ".eval-lock"

for name in sys.argv[1:]:
    d = HERE / "runs" / name
    s = json.loads((d / "summary.json").read_text())
    if s.get("eval_result"):
        continue
    while True:
        try:
            LOCK.mkdir()
            break
        except FileExistsError:
            time.sleep(2)
    try:
        task = T.Task(s["args"]["task"])
        s.update(loop.evaluate(d, task.crate, task))
    finally:
        LOCK.rmdir()
    (d / "summary.json").write_text(json.dumps(s, indent=1, default=str))
    print(name, s.get("eval_passed"), s.get("eval_result"), s.get("eval_last"), flush=True)
