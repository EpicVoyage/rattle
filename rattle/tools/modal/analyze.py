# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

"""analyze.py RESULTS/TAG [cold|then]: where a run's time went, from the antt wrapper's log.

Per phase (Syntax, Part, Crate/Imported = names, Mir, Survey, Piece, ...): the count, the sum and the
largest of the processes' wall times, and the stretch from the first start to the last end. Then the
run's wall split by how many antt ran at once: time with none (Bash, awk, sed between steps), with one
(the serial part: the critical path stage0's order forces), and with two or more.
"""

import collections
import json
import pathlib
import re
import sys


def phase(step):
    if step.startswith("Step"):
        step = step[4:]
    for name, pattern in (("names", r"^(Part\d+|Crate|Imported)_"), ("Syntax", r"^Syntax\d+_"),
                          ("Mir", r"^Mir\d+$"), ("Survey", r"^Survey"), ("Piece", r"^Piece\d+$")):
        if re.match(pattern, step):
            return name
    return re.sub(r"\d+.*$", "", step) or step


def main(folder, label="cold"):
    folder = pathlib.Path(folder)
    rows = []
    for line in (folder / f"{label}.steps.tsv").read_text().splitlines():
        f = line.split("\t")
        if len(f) < 6:
            continue
        timing = f[3].split()
        rows.append((float(f[0]), float(f[1]), int(f[2]), f[4], f[5],
                     float(timing[1]) + float(timing[2]) if len(timing) == 4 else 0.0,
                     int(timing[3]) if len(timing) == 4 else 0))
    if not rows:
        print("no steps")
        return
    t0 = min(r[0] for r in rows)
    t1 = max(r[1] for r in rows)
    result = json.loads((folder / "result.json").read_text())
    wall = result["runs"][label]["wall"]
    by = collections.defaultdict(list)
    for r in rows:
        by[phase(r[4])].append(r)
    print(f"{folder.name} {label}: wall {wall} s; antt processes {len(rows)}, from first start to last end "
          f"{t1 - t0:.0f} s; CPU {sum(r[5] for r in rows):.0f} s in antt")
    print(f"{'phase':10} {'n':>5} {'sum s':>8} {'max s':>7} {'span s':>7} {'max RSS GB':>10}")
    for name, rs in sorted(by.items(), key=lambda kv: min(r[0] for r in kv[1])):
        print(f"{name:10} {len(rs):5d} {sum(r[1] - r[0] for r in rs):8.0f} {max(r[1] - r[0] for r in rs):7.1f} "
              f"{max(r[1] for r in rs) - min(r[0] for r in rs):7.0f} {max(r[6] for r in rs) / 1e6:10.2f}")
    # Concurrency profile over [t0, t1], and which phase runs alone when one antt runs.
    events = sorted([(r[0], 1, i) for i, r in enumerate(rows)] + [(r[1], -1, i) for i, r in enumerate(rows)])
    at, serial_by = collections.Counter(), collections.Counter()
    active, last = set(), t0
    for t, d, i in events:
        at[len(active)] += t - last
        if len(active) == 1:
            serial_by[phase(rows[next(iter(active))][4])] += t - last
        (active.add if d == 1 else active.discard)(i)
        last = t
    print("alone (one antt running), by phase: " + ", ".join(f"{k} {v:.0f} s" for k, v in serial_by.most_common()))
    print("antt at once: " + ", ".join(f"{k}: {v:.0f} s" for k, v in sorted(at.items())))
    print(f"outside antt's span (set-up, mounts, the end): {wall - (t1 - t0):.0f} s")


if __name__ == "__main__":
    main(*sys.argv[1:3])
