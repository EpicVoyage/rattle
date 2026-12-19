#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""triage.py RUN OUT [REPO]: the results of ladder-all.sh's lanes in RUN, joined with each program's catalog
entry, sorted into causes. Writes OUT/results.tsv (every program), OUT/triage.tsv (every program
that did not pass, with its cause, class and evidence) and OUT/summary.md (totals per rung, per
feature of the catalog's `needs`, per cause, and build times).

A cause is the first rule of RULES whose pattern matches the program's evidence: its verdict detail,
the errors that the build log names, and the first lines of its stderr. Each rule gives a class:
  x86-only       the program or a crate below it supports only x86_64-linux (#![targets]), or it runs
                 x86 machine code or asm
  macos          macOS works so by design (a hard limit, no such interface), not the port
  shim           a Linux call or behaviour that the Darwin shim does not give
  compiler-a64   a bug in the compiler's arm64 path (assembler, codegen's A64 branches, Mach-O link)
  port-link      the Mac link step or the image layout (P3.9/link.sh, ld)
  harness        the ladder's catalog or hook does not build it as Bazel does (an attribute it drops, no
                 foreign code); not a port fault, and the program is untested here
  stage0-only    built by stage 0 by design (reference/tests), which the compiler is not
  load           timed out only because the machine was loaded; passed when run again
  too-large      a manual test too big to build here in the time limit
  unknown        not triaged
"""
import collections, glob, json, os, re, sys

RULES = [
    # (cause, class, regex over the evidence)
    ("crate supports only x86_64-linux", "x86-only",
     r"doesn't support `aarch64-macos`|one of its dependencies doesn't"),
    ("ulimit beyond macOS's limits (stack hard limit 64 MiB; no RLIMIT_AS)", "macos",
     r"the shell refused: ulimit"),
    ("image larger than the room below dyld's shared region", "port-link",
     r"dyld cache '\(null\)' not loaded|syscall to map cache into shared region failed"),
    ("Mach-O object writer: a section with relocations must stay under 2 GiB (link/src/macho/object.rt:69, "
     "format.rt:83); the message (cli/src/messages.rt:106) names MAX_IMAGE_BYTES instead",
     "compiler-a64", r"don't fit in the \d+ GiB of memory that an executable may use"),
    ("an expected file that a genrule makes, which the catalog doesn't run", "harness", r"^can't read "),
    ("FFI: the hook links no foreign code - neither cc_deps nor the `shims` step's generated Rust "
     "(bazel/foreign.bzl compile_shims), so ld misses _rattle_shim_*/C symbols", "harness",
     r"Undefined symbols for architecture arm64"),
    ("the catalog/hook carries no crate_features, crate_env, crate_edition, debug_assertions or cc_deps "
     "(Bazel's --cfg feature, --env, --edition, the test's own C objects), so the build differs from Bazel's", "harness", r"BAZEL-ATTRIBUTE|the build gives no variable of this name"),
    ("reference/tests are stage 0's (run.sh builds them with stage0.sh); the compiler refuses helper "
     "`declared` (`add<level l>`)", "stage0-only",
     r"can bind only the logic's level"),
]


# Programs whose cause was found by hand (the README gives the evidence): id -> (cause, class).
KNOWN = {
    "tests/buffer_lists:buffer_lists":
        ("shim: readv/writev (and preadv/pwritev/...2) with 0 buffers; Linux returns 0, macOS gives EINVAL "
         "(runtime/darwin/shim.c:564 vector_count passes 0 on)", "shim"),
    "tests/config:large_code": ("manual test (BUILD.bazel: over 2 GiB of code, run only when named): interface 1151 s + codegen-interface "
         "1093 s, object unfinished at the 3600 s build limit (load ~15); its __text would also pass the Mach-O "
         "object's 2 GiB section limit, as large_data", "too-large"),
    "tests/config:large_code_optimized": ("manual test (BUILD.bazel: over 2 GiB of code, run only when named): unfinished at the 3600 s build limit (load ~15); its __text would also pass the Mach-O "
         "object's 2 GiB section limit, as large_data", "too-large"),
    "tests/dialect/conditions/assertions:assertions":
        ("the catalog drops crate `released`'s debug_assertions = False, so its debug_assert! fires", "harness"),
    "tests/buffer_lists/offsets:offsets":
        ("shim: pwritev2 with RWF_APPEND is refused (shim.c:598, flags beyond HIPRI|DSYNC|SYNC give EOPNOTSUPP)",
         "shim"),
    "tests/programs/quadratic/solve:solve":
        ("its input and output come from a genrule, which the catalog doesn't run", "harness"),
    "library/std/tests/system/ls:ls":
        ("reads library/std/tests/system/ls/listed from the workspace root (Bazel's runfiles); the ladder "
         "runs it in a scratch folder (ladder.pl:234)", "harness"),
    "tests/library/paths:tree":
        ("APFS refuses a file name that is not UTF-8 (b\"\\xff\", tree.rt:39): EILSEQ (84)", "macos"),
    "tests/programs/linux/others:others":
        ("shim: tee and splice are not given (shim.c:44 `N splice tee`), status 1 = moves_between_pipes; "
         "the test asks for Linux's raw calls, which macOS has no counterpart of", "macos"),
    "tests/library/pointers/heap:rebuild":
        ("is_dense() is false: the heap's 512 KiB parts are not mostly adjacent. Linux's mmap hands out "
         "neighbouring regions top-down, macOS's doesn't (not traced further; a shim mmap hint could match it)",
         "shim"),
    "library/std/tests/system/signals:signals":
        ("shim: signalfd4 is not given (shim.c:77 `N signalfd4`), so Signals::new fails", "shim"),
    "tests/programs/linux/options:options":
        ("socket options: a boolean option set to 1 reads back 512 (macOS's getsockopt gives the flag bit, "
         "SO_REUSEPORT 0x200; the shim should give 0/1), and Linux's defaults differ (buffer sizes, 9 vs 8, "
         "64 vs 65535)", "shim"),
    "tests/ffi/large_values:large_values":
        ("the A64 FFI adapter caps a frame and each side's stack arguments at 1 GiB "
         "(abi/ffi/adapters/src/code.rt:520 MAX_FRAME_BYTES, checked at :607) so offsets fit 32 bits; x86 allows "
         "MAX_TYPE_BYTES. The test passes 2.2 GB by value (manual; also needs -s unlimited)", "compiler-a64"),
    "tests/buffer_lists/messages:messages":
        ("shim: recvmsg/sendmsg with 0 buffers; Linux takes it, macOS gives EMSGSIZE (checked: recvmsg(0 iov, "
         "MSG_DONTWAIT) = -1 errno 40), so has_nothing() sees no EAGAIN", "shim"),
    "tests/library/net:options":
        ("IPv4 multicast from a socket bound to 127.0.0.1: macOS's sendto to 239.1.2.3 gives EADDRNOTAVAIL "
         "(checked in C, before and after the join; Linux sends it over lo), so group_v4() fails", "macos"),
    "tests/library/io:extensions":
        ("/dev/null's device number: Linux 1:3 (259), macOS 3:2 (770, which the shim encodes rightly)", "macos"),
    "tests/programs/linux/signals:signals":
        ("shim: signalfd4 is not given (shim.c:77 `N signalfd4`), so Signals::new fails", "shim"),
    "tests/programs/linux/tcp:tcp":
        ("Linux-only TCP options (TCP_QUICKACK 12, TCP_USER_TIMEOUT 18, TCP_RTO_MAX_MS 44, TCP_RTO_MIN_US 45, "
         "TCP_INFO 11): the shim answers ENOPROTOOPT (-92)", "macos"),
    "tests/programs/linux/unclaimed:unclaimed":
        ("shim: nanosleep(NULL, NULL) dereferences the null pointer (shim.c:1607 memcpy) where Linux gives "
         "EFAULT; SIGSEGV after `hi`", "shim"),
}


def rule_attributes(repo, p):
    """The attribute names in the program's Bazel rule (its BUILD file from p["line"] to the rule's end)."""
    try:
        lines = open(os.path.join(repo, p["build_file"])).read().splitlines()[p["line"] - 1:]
    except (OSError, KeyError, TypeError):
        return set()
    names, depth = set(), 0
    for l in lines:
        m = re.match(r"\s+(\w+)\s*=", l)
        if m and depth == 1:
            names.add(m.group(1))
        depth += l.count("(") + l.count("[") + l.count("{") - l.count(")") - l.count("]") - l.count("}")
        if depth <= 0 and names:
            break
    return names


def load_tsv(path):
    with open(path) as f:
        head = f.readline().rstrip("\n").split("\t")
        return [dict(zip(head, l.rstrip("\n").split("\t"))) for l in f]


def evidence(folder, row):
    parts = [row.get("detail", "")]
    log = os.path.join(folder, "build.log")
    if os.path.exists(log):
        text = open(log, errors="replace").read()
        errs = [l for l in text.splitlines() if "error" in l or "PROBLEM" in l or "panicked" in l or "Undefined symbols" in l]
        errs = list(dict.fromkeys(errs))   # each distinct line once (cached failures repeat)
        parts += errs[-8:]
        if row["verdict"].startswith("BUILD"):
            parts.append(text[-1500:])
    err = os.path.join(folder, "stderr")
    if os.path.exists(err):
        lines = [l for l in open(err, errors="replace").read().splitlines() if l.strip() and "ENOSYS statx" not in l]
        parts += lines[:6]
    return "\n".join(parts)


def main():
    run, out = sys.argv[1], sys.argv[2]
    repo = sys.argv[3] if len(sys.argv) > 3 else None
    # RERUN=results.tsv: a later run of some programs (the timeouts, and the two in flight while the
    # coordinator paused the run); its verdict goes in the `rerun` column.
    reruns = {r["id"]: r for r in load_tsv(os.environ["RERUN"])} if os.environ.get("RERUN") else {}
    os.makedirs(out, exist_ok=True)
    progs = {}
    for lane in sorted(glob.glob(os.path.join(run, "lanes", "lane-*.json"))):
        for p in json.load(open(lane))["programs"]:
            progs[p["id"]] = p
    rows = []
    for res in sorted(glob.glob(os.path.join(run, "lane-*", "results.tsv"))):
        lane = os.path.dirname(res)
        for r in load_tsv(res):
            r["lane"] = os.path.basename(lane)
            folder = glob.glob(os.path.join(lane, "%04d-*" % int(r["order"])))
            r["folder"] = folder[0] if folder else ""
            rows.append(r)
    rows.sort(key=lambda r: int(r["order"]))
    tri = []
    for r in rows:
        p = progs.get(r["id"], {})
        r["needs"] = ",".join(p.get("needs", [])) or "-"
        r["kind"] = p.get("kind", "-")
        if r["id"] in reruns:
            q = reruns[r["id"]]
            r["rerun"] = "%s build %s s run %s s" % (q["verdict"], q["build_s"], q["run_s"])
            if r["verdict"] == "TIMEOUT" and q["verdict"] == "PASS":
                r["cause"], r["class"] = ("slow under load: no exit in 60 s at load ~15 on the efficiency cores; "
                                          "passed on rerun with -t 600 (%s s)" % q["run_s"], "load")
                tri.append(r)
                continue
        if r["verdict"] in ("PASS", "SKIP"):
            r["cause"], r["class"] = ("-", "-") if r["verdict"] == "PASS" else (r["detail"], "not runnable")
            continue
        ev = evidence(r["folder"], r)
        r["cause"], r["class"] = "untriaged", "unknown"
        # A Bazel attribute that the catalog doesn't carry: the build differs from Bazel's.
        dropped = {"crate_features", "crate_env", "crate_edition", "debug_assertions"}
        dropped.add("cc_deps")   # its C (constructors, alwayslink) changes the program even when ld finds all
        attrs = (rule_attributes(repo, p) if repo else set()) & dropped
        if attrs:
            ev = "BAZEL-ATTRIBUTE %s\n" % ",".join(sorted(attrs)) + ev
        for cause, cls, pat in ([(KNOWN[r["id"]][0], KNOWN[r["id"]][1], "")] if r["id"] in KNOWN else []) + RULES:
            if re.search(pat, ev, re.M):
                r["cause"], r["class"] = cause, cls
                break
        r["evidence"] = " | ".join(l.strip() for l in ev.splitlines() if l.strip())[:600].replace("\t", " ")
        tri.append(r)
    cols = ["order", "rung", "verdict", "build_s", "status", "wanted", "run_s", "id", "kind", "needs", "cause", "class",
            "rerun"]
    with open(os.path.join(out, "results.tsv"), "w") as f:
        f.write("\t".join(cols) + "\n")
        for r in rows:
            f.write("\t".join(str(r.get(c, "-")) for c in cols) + "\n")
    with open(os.path.join(out, "triage.tsv"), "w") as f:
        f.write("\t".join(cols + ["folder", "evidence"]) + "\n")
        for r in tri:
            f.write("\t".join(str(r.get(c, "-")) for c in cols + ["folder", "evidence"]) + "\n")

    def table(key):
        t = collections.defaultdict(collections.Counter)
        for r in rows:
            for k in key(r):
                t[k][r["verdict"]] += 1
                t[k]["all"] += 1
        return t
    verdicts = ["PASS", "FAIL", "TIMEOUT", "BUILD-FAIL", "BUILD-TIMEOUT", "SKIP"]
    lines = ["# Ladder results: %s" % run, ""]
    for title, key in (("rung", lambda r: [r["rung"]]),
                       ("feature (the catalog's `needs`; a program counts under each it has)",
                        lambda r: r["needs"].split(",") if r["needs"] != "-" else ["(none)"])):
        t = table(key)
        lines += ["## By %s" % title, "", "| %s | all | %s |" % (title.split(" ")[0], " | ".join(verdicts)),
                  "|---|---|%s" % ("---|" * len(verdicts))]
        for k in sorted(t):
            lines.append("| %s | %d | %s |" % (k, t[k]["all"], " | ".join(str(t[k][v]) for v in verdicts)))
        tot = collections.Counter(r["verdict"] for r in rows)
        lines += ["| **all** | %d | %s |" % (len(rows), " | ".join(str(tot[v]) for v in verdicts)), ""]
    causes = collections.Counter((r["class"], r["cause"]) for r in tri)
    lines += ["## Causes of the programs that did not pass", "", "| class | cause | programs |", "|---|---|---|"]
    for (cls, cause), n in sorted(causes.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append("| %s | %s | %d |" % (cls, cause, n))
    lines.append("")
    classes = sorted(set(r["class"] for r in tri))
    by_class = collections.Counter(r["class"] for r in tri)
    lines += ["## The programs that did not pass, by class", "", "| class | programs |", "|---|---|"]
    lines += ["| %s | %d |" % (c, by_class[c]) for c in sorted(by_class, key=lambda c: -by_class[c])]
    lines += ["", "## By feature and class (programs that did not pass)", "",
              "| feature | %s |" % " | ".join(classes), "|---|%s" % ("---|" * len(classes))]
    fc = collections.defaultdict(collections.Counter)
    for r in tri:
        for k in (r["needs"].split(",") if r["needs"] != "-" else ["(none)"]):
            fc[k][r["class"]] += 1
    for k in sorted(fc):
        lines.append("| %s | %s |" % (k, " | ".join(str(fc[k][c]) for c in classes)))
    lines.append("")
    builds = sorted(float(r["build_s"]) for r in rows if r["build_s"] not in ("-", ""))
    if builds:
        by_rung = collections.defaultdict(list)
        for r in rows:
            if r["build_s"] not in ("-", "") and r["verdict"] not in ("BUILD-FAIL", "BUILD-TIMEOUT"):
                by_rung[r["rung"]].append(float(r["build_s"]))
        lines += ["## Build times (programs that built; hook wall time: selfbuild, link, Mac link)", "",
                  "| rung | programs | median s | max s | sum s |", "|---|---|---|---|---|"]
        for k in sorted(by_rung):
            b = sorted(by_rung[k])
            lines.append("| %s | %d | %.1f | %.1f | %.0f |" % (k, len(b), b[len(b) // 2], b[-1], sum(b)))
        lines.append("")
        lines.append("All builds, failed ones included: %d, sum %.0f s, median %.1f s, max %.1f s." % (
            len(builds), sum(builds), builds[len(builds) // 2], builds[-1]))
    open(os.path.join(out, "summary.md"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print("untriaged: %d" % sum(1 for r in tri if r["class"] == "unknown"))


if __name__ == "__main__":
    main()
