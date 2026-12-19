#!/usr/bin/env python3
"""reflow.py FILE MODULE...: sorts (ASCII) and rewraps to 100 columns the `from MODULE use` lists of an AnTT file."""
import re, sys
path = sys.argv[1]
s = open(path, encoding="utf-8").read()
for module in sys.argv[2:]:
    m = re.search(r"^from " + re.escape(module) + r" use\n?((?:[ \t]+.*\n|.*\n)(?:    .*\n)*)", s, re.M)
    head = f"from {module} use"
    start = s.index(head + "\n") if (head + "\n") in s else s.index(head + " ")
    end = start + len(head)
    rest = s[end:]
    # the list runs over this line and the indented ones after it
    lines = rest.split("\n")
    taken = [lines[0]]
    for l in lines[1:]:
        if l.startswith("    "):
            taken.append(l)
        else:
            break
    text = "\n".join(taken)
    names = sorted({n.strip() for n in text.replace("\n", " ").split(",") if n.strip()})
    one = head + " " + ", ".join(names)
    if len(one) <= 100:
        out = one
    else:
        out_lines, line = [], "   "
        for n in names:
            if len(line) + len(n) + 2 > 100:
                out_lines.append(line.rstrip())
                line = "   "
            line += " " + n + ","
        out_lines.append(line.rstrip(","))
        out = head + "\n" + "\n".join(out_lines)
    s = s[:start] + out + s[end + len(text):]
open(path, "w", encoding="utf-8").write(s)
