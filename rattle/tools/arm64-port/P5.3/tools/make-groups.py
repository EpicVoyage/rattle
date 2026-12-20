#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""make-groups.py BASE TREE OUT: writes P5.3's group patches OUT/groups/gN.diff (each against the one before,
the first against BASE) and OUT/patch.diff (BASE to TREE), and the trees in between under OUT/states/gN.

BASE and TREE are folders that hold `rattle/`. Each changed file belongs to one group (FILES below), except the
shared files of std's OS layer (SHARED), in which each group's lines are a block that starts with a line
`// gN: ...` and ends before the next empty line: the state after group N keeps the blocks of groups up to N.
A file that the tree removes (os.rt, which becomes os.rs) goes with its group too."""
import os, re, shutil, subprocess, sys

GROUPS = [
    ("g5", "threads and time: nanosleep, sched_getaffinity; the clock read without a copy"),
    ("g6", "sockets: socket, bind, connect, accept4, listen, send/recv, poll, options (TCP, UDP, DNS's transport)"),
    ("g7", "processes and pipes: std::os::darwin::process (posix_spawn, waitpid), pipe2"),
    ("g8", "env and args: getpid, getuid, getcwd, chdir"),
    ("g9", "signals: signalfd and rt_sigprocmask over a kqueue and pthread_sigmask"),
    ("g10", "random bytes: getrandom over getentropy"),
    ("g11", "the rest of fs and io: vectored and positioned IO, seek, sync, links (and /proc/self/exe, for current_exe), modes, owners, times, renames, locks, terminals"),
    ("g12", "env::consts: the target's names, not always x86_64-linux's (M4.3 found it)"),
    ("g13", "the shim and the runtime, for os::linux's callers: M1PLUS's gaps (empty buffer lists, RWF_APPEND, nanosleep(NULL), on/off options, aligned 2 MiB mappings)"),
]
L = "rattle/library/"
S = L + "std/src/"
FILES = {
    "g5": [S + "sys/macos/threads.rt", S + "thread/sleeping.rt", S + "thread/parallelism.rt"],
    "g6": [S + "sys/macos/net.rt", S + "net/socket.rt", S + "net/socket/options.rt"],
    "g7": [S + "os.rt", S + "os.rs", S + "os/darwin.rt", S + "os/darwin/process.rt", S + "sys/macos/pipes.rt", S + "io/pipe.rt"],
    "g8": [S + "sys/macos/identity.rt", S + "env/strings.rt", S + "fs/working.rt", S + "process.rt"],
    "g9": [S + "sys/macos/signals.rt", S + "signal.rt"],
    "g10": [S + "sys/macos/random.rt", S + "collections/hash_map/random_state.rt", S + "net/dns/exchange.rt"],
    "g11": [S + "sys/macos/files.rt"] + [S + f for f in (
        "fs/file/other_calls.rt", "fs/create.rt", "io/vectored.rt", "fs/rename.rt", "fs/remove.rt", "fs/attributes.rt",
        "fs/ownership.rt", "os/fd/owned.rt", "io/terminal.rt", "io/seek.rt", "fs/file/offsets.rt", "fs/times.rt")]
        + [L + "third_party/rust/std/src/fs/" + f for f in ("control.rt", "links.rt", "tree.rt")],
    "g12": [S + "env.rt", S + "env/consts.rs"],
    "g13": ["rattle/compiler/backend/runtime/darwin/shim.c", "rattle/compiler/backend/runtime/darwin/threads.c"],
}
SHARED = [S + "sys/macos.rt", S + "sys/linux.rt", S + "sys/darwin.rt"]
MARK = re.compile(r"^\s*// (g\d+): ")


def number(group):
    return int(group[1:])


def keep_blocks(text, upto):
    out, dropping = [], False
    for line in text.split("\n"):
        m = MARK.match(line)
        if m:
            dropping = number(m.group(1)) > upto
        elif not line.strip():
            dropping = False
        if not dropping:
            out.append(line)
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).rstrip("\n") + "\n"


def changed(base, tree):
    """Every file under rattle/library and rattle/compiler/backend/runtime/darwin that differs."""
    names = set()
    for top in ("rattle/library", "rattle/compiler/backend/runtime/darwin"):
        for root in (base, tree):
            for d, _, fs in os.walk(os.path.join(root, top)):
                for f in fs:
                    if not os.path.islink(os.path.join(d, f)):
                        names.add(os.path.relpath(os.path.join(d, f), root))
    out = []
    for n in sorted(names):
        a, b = os.path.join(base, n), os.path.join(tree, n)
        if not (os.path.exists(a) and os.path.exists(b) and open(a, "rb").read() == open(b, "rb").read()):
            out.append(n)
    return out


def write_diff(old, new, path):
    """A `git apply -p1` patch from folder `old` to folder `new` (same layout), written to `path`."""
    tmp = path + ".work"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    os.symlink(os.path.abspath(old), os.path.join(tmp, "a"))
    os.symlink(os.path.abspath(new), os.path.join(tmp, "b"))
    p = subprocess.run(["git", "-c", "core.quotepath=off", "diff", "--no-index", "--no-renames", "--no-prefix", "--", "a/", "b/"],
                       cwd=tmp, capture_output=True, text=True, env=dict(os.environ, GIT_CEILING_DIRECTORIES=tmp))
    shutil.rmtree(tmp)
    # With --no-prefix the folders' names are the prefixes; a new or a removed file names one folder twice.
    text = re.sub(r"^diff --git [ab]/(\S+) [ab]/(\S+)$", r"diff --git a/\1 b/\2", p.stdout, flags=re.M)
    open(path, "w").write(text)
    return text.count("\ndiff --git") + text.startswith("diff --git")


def main():
    base, tree, out = sys.argv[1:4]
    files = changed(base, tree)
    owner = {}
    for g, fs in FILES.items():
        for f in fs:
            # A file of std/src may be a link to third_party's; the patch has the real file.
            real = os.path.relpath(os.path.realpath(os.path.join(tree, f)), os.path.realpath(tree))
            owner[real] = owner[f] = g
    unowned = [f for f in files if f not in owner and f not in SHARED]
    if unowned:
        sys.exit("make-groups: no group for " + ", ".join(unowned))
    os.makedirs(os.path.join(out, "groups"), exist_ok=True)
    states = os.path.join(out, "states")
    shutil.rmtree(states, ignore_errors=True)
    previous = base
    for g, what in GROUPS:
        state = os.path.join(states, g)
        for f in files:
            # Only what a diff needs: the files that change at all.
            src = tree if (f in SHARED or number(owner.get(f, "g0")) <= number(g)) else base
            dst = os.path.join(state, f)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            s = os.path.join(src, f)
            if f in SHARED:
                open(dst, "w").write(keep_blocks(open(s).read(), number(g)))
            elif os.path.exists(s):
                shutil.copyfile(s, dst)
        prev_state = os.path.join(states, "base") if previous == base else previous
        if previous == base:
            for f in files:
                s, dst = os.path.join(base, f), os.path.join(prev_state, f)
                if os.path.exists(s):
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copyfile(s, dst)
        n = write_diff(prev_state, state, os.path.join(out, "groups", g + ".diff"))
        print("%s: %d files: %s" % (g, n, what))
        previous = state
    final = os.path.join(states, GROUPS[-1][0])
    for f in SHARED:
        if open(os.path.join(final, f)).read() != open(os.path.join(tree, f)).read():
            sys.exit("make-groups: %s after the last group differs from the tree's (a block without a mark?)" % f)
    n = write_diff(os.path.join(states, "base"), final, os.path.join(out, "patch.diff"))
    print("patch.diff: %d files" % n)


main()
