"""exp2: run the hidden test apps and collect every check's verdict (used by modal_run.py on Modal and by
eval.sh natively). A test app prints `ok ID NAME` / `FAIL ID NAME` per check and exits with the first failing
ID; given an argument FROM it skips the checks below FROM. After a crash (a signal, e.g. SIGILL from a panic)
or a timeout, the check after the last one printed is marked `crash` and the app runs again from the check
after that, so one crash costs one check, not the rest of the app."""

import signal
import subprocess
import time


def run_app(path, ids, timeout_s=20, max_runs=80):
    """ids: the app's check IDs in order. Returns {"checks": {id: verdict}, "runs": [...]}."""
    verdict = {}
    runs = []
    frm = None
    while len(runs) < max_runs:
        args = [path] + ([str(frm)] if frm is not None else [])
        t0 = time.time()
        try:
            p = subprocess.run(args, capture_output=True, timeout=timeout_s)
            status, out, err = p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired as e:
            status, out, err = None, e.stdout or b"", e.stderr or b""
        out = out.decode("utf-8", "replace")
        err = err.decode("utf-8", "replace")
        printed = []
        for line in out.splitlines():
            parts = line.split(" ", 2)
            if len(parts) >= 2 and parts[0] in ("ok", "FAIL") and parts[1].isdigit():
                verdict[int(parts[1])] = "ok" if parts[0] == "ok" else "fail"
                printed.append(int(parts[1]))
        run = {"from": frm, "status": status, "printed": len(printed), "s": round(time.time() - t0, 3)}
        if status is not None and status < 0:
            run["signal"] = signal.Signals(-status).name
        if err.strip():
            run["stderr"] = err[-400:]
        finished = status is not None and status >= 0 and any(l.startswith("cfg tests ") for l in out.splitlines())
        runs.append(run)
        if finished:
            break
        # Crashed or timed out: the check after the last one printed (or the first one this run should run).
        if printed:
            k = ids.index(printed[-1]) + 1
        else:
            k = 0 if frm is None else ids.index(frm)
        if k >= len(ids):
            break
        bad = ids[k]
        verdict[bad] = "timeout" if status is None else "crash"
        run["crashed_in"] = bad
        if k + 1 >= len(ids):
            break
        frm = ids[k + 1]
    for i in ids:
        verdict.setdefault(i, "not-run")
    return {"checks": verdict, "runs": runs}


def run_all(paths, apps, timeout_s=20):
    """paths: {app: executable path}; apps: {app: [[id, name], ...]}."""
    return {name: run_app(paths[name], [i for i, _ in apps[name]], timeout_s) for name in sorted(paths)}
