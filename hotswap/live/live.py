# SPDX-License-Identifier: Apache-2.0
"""Single-owner session store. Only compilation runs in the background."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
import shlex
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
LIMIT = 2**32


@dataclass(frozen=True)
class Old:
    count: int
    name: str


@dataclass(frozen=True)
class New:
    count: int
    first: str
    last: str
    space: bool  # rRETL residual


def forward(old):
    first, sep, last = old.name.partition(" ")
    return New(old.count, first, last, bool(sep))


def inverse(new):
    old = Old(new.count, new.first + (" " if new.space else "") + new.last)
    if not 0 <= new.count < LIMIT or forward(old) != new:
        raise ValueError("edit would lose data on rollback")
    return old


def run(binary, count):
    output = subprocess.check_output([binary, str(count)], timeout=5)
    if not output.strip().isdigit():
        raise ValueError("invalid counter output")
    result = int(output)
    if result >= LIMIT:
        raise ValueError("counter would no longer fit v1")
    return result


def build(version, directory):
    binary = directory / version
    subprocess.run(["/opt/homebrew/bin/bash", HERE / "../../rattle/tools/rattle-mac/build.sh",
                    HERE / (version + ".crates"), "-o", binary], check=True)
    run(binary, 0)
    return binary


class Store:
    def __init__(self, original):
        self.rows = {"ada": Old(0, "Ada Lovelace"), "grace": Old(0, "Grace")}
        self.original = original
        self.upgrade = None

    def request(self, key, action, value=None):
        row = self.rows[key]
        if self.upgrade is None and isinstance(row, New):
            row = inverse(row)
        elif self.upgrade is not None and isinstance(row, Old):
            row = forward(row)
        if action == "tick":
            row = replace(row, count=run(self.upgrade or self.original, row.count))
        elif action == "surname" and isinstance(row, New) and value is not None:
            row = replace(row, last=value, space=row.space or bool(value))
        elif action != "get":
            raise ValueError("use get, tick or surname (v2 only)")
        if isinstance(row, New):
            inverse(row)
        self.rows[key] = row
        return row


def main():
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
        directory = Path(tmp)
        store = Store(build("v1", directory))
        pending = None
        print("build | switch | rollback | get KEY | tick KEY | surname KEY NAME | rows | quit")
        while True:
            try:
                cmd = shlex.split(input("live> "))
                if cmd == ["quit"]:
                    break
                if cmd == ["build"]:
                    if pending and not pending.done():
                        raise ValueError("already building")
                    target = Path(tempfile.mkdtemp(dir=directory))
                    pending = pool.submit(build, "v2", target)
                elif cmd == ["switch"]:
                    if not pending or not pending.done():
                        raise ValueError("no completed build")
                    candidate, pending = pending, None
                    store.upgrade = candidate.result()
                    print("v2 active")
                elif cmd == ["rollback"]:
                    store.upgrade = None
                    pending = None
                    print("v1 active")
                elif cmd == ["rows"]:
                    print(store.rows)
                elif len(cmd) in (2, 3):
                    print(store.request(cmd[1], cmd[0], *cmd[2:]))
                else:
                    print("unknown command")
            except EOFError:
                break
            except (KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
                print("rejected", error)


if __name__ == "__main__":
    main()
