"""Arm D's loop on the Mac: generate bodies on Modal (SGLang fork), splice, check, repair, merge, score.

    MODAL_PROFILE=rattle nice -n 10 /Volumes/StorSSD/modal-venv/bin/python loop.py RUN --mode fork|serial|fork3

fork   16 branches forked from one shared prefix (greedy); each failing branch gets its own compiler
       error appended and is regenerated (same prefix, so the cache hit continues); at most 3 rounds.
serial the same model writes all 16 bodies in ONE generation (greedy); one repair generation per round
       for all failing bodies; at most 3 rounds.
fork3  3 samples per function (48 branches, temperature 0.7), check.sh picks the first that passes;
       functions with no passing sample get repairs of all 3 samples, at most 3 rounds.

Each body is checked alone: the concept with only that stub replaced, `FAST=1 check.sh` (the object
step: type and borrow check of the bodies; the signatures cannot change since only the body is
spliced). Then all chosen bodies go into one crate, the full check.sh runs, and eval.sh scores it
(the hidden tests: used only to score the final crate, never as feedback).

Everything is written to runs/RUN/: events.jsonl (each generation and check), branches/ (each
checked copy), kvmap/ (the final crate), summary.json, eval.log.
"""

import argparse
import concurrent.futures as cf
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

import modal

import prompt as P

HERE = pathlib.Path(__file__).resolve().parent
EXP = P.EXP
CHECK = EXP / "check.sh"
EVAL = EXP / "eval.sh"
SKELETON = EXP / "skeleton"
CHECK_JOBS = 4

# Modal's list prices (per second): H100, physical core, GiB of memory. Upper bound: the whole wall
# time of a run is billed, including the time the GPU waits for check.sh.
GPU_RATE = 4.29 / 3600  # `modal billing rates`, 2026-12-19
CORE_RATE = 0.0473 / 3600
GIB_RATE = 0.008 / 3600
RATE = GPU_RATE + 4 * CORE_RATE + 32 * GIB_RATE  # the Coder container: H100, 4 cores, 32 GiB

LINT = [("todo!", "todo!"), ("unimplemented!", "unimplemented!"), ("panic!", "panic!"),
        (".unwrap()", "unwrap()"), (".expect(", "expect()"), ("unreachable!", "unreachable!"),
        ("assert!", "assert!"), ("assert_eq!", "assert_eq!")]


def now():
    return time.time()


class Run:
    def __init__(self, name, mode, rounds):
        self.name, self.mode, self.rounds = name, mode, rounds
        self.dir = HERE / "runs" / name
        if self.dir.exists():
            sys.exit(f"{self.dir} exists")
        (self.dir / "branches").mkdir(parents=True)
        self.events = open(self.dir / "events.jsonl", "a")
        self.concept = P.CONCEPT.read_text()
        self.prefix = P.build_prefix()
        (self.dir / "prefix.txt").write_text(self.prefix)
        self.coder = modal.Cls.from_name("rattle-exp1-armD", "Coder")()
        self.phases = []
        self.gens = []
        self.checks = []

    def log(self, event, **kw):
        kw = {"event": event, "t": round(now(), 3), **kw}
        self.events.write(json.dumps(kw) + "\n")
        self.events.flush()

    def phase(self, name, t0):
        d = round(now() - t0, 2)
        self.phases.append((name, d))
        print(f"[{self.name}] {name}: {d} s", flush=True)
        return d

    # ------------------------------------------------------------------------------------ generation
    def generate(self, label, conts, **kw):
        t0 = now()
        r = self.coder.branches.remote(self.prefix, conts, **kw)
        wall = now() - t0
        m = r["meta"]
        g = {
            "label": label, "branches": len(conts), "mac_wall_s": round(wall, 3), "container_wall_s": r["wall_s"],
            "prefix_commit_s": r["prefix_commit_s"], "branches_s": r["branches_s"],
            "prompt_tokens": sum(x.get("prompt_tokens") or 0 for x in m),
            "cached_tokens": sum(x.get("cached_tokens") or 0 for x in m),
            "decode_tokens": sum(x.get("completion_tokens") or 0 for x in m),
            "decode_tokens_max": max((x.get("completion_tokens") or 0) for x in m),
            "finish": [str((x.get("finish_reason") or {}).get("type") if isinstance(x.get("finish_reason"), dict)
                           else x.get("finish_reason")) for x in m],
            "per_branch": m, "meta_keys": r.get("meta_keys"),
        }
        g["prefilled_tokens"] = g["prompt_tokens"] - g["cached_tokens"]
        self.gens.append(g)
        self.log("gen", **g, texts=r["texts"])
        print(f"[{self.name}] gen {label}: {len(conts)} branches, {g['decode_tokens']} decode tokens "
              f"(max {g['decode_tokens_max']}), prompt {g['prompt_tokens']} of which cached {g['cached_tokens']}, "
              f"container {r['wall_s']} s (prefix commit {r['prefix_commit_s']} s)", flush=True)
        return r["texts"]

    # ---------------------------------------------------------------------------------------- checks
    def check_one(self, tag, name, block):
        d = self.dir / "branches" / tag
        if block is None:
            return {"tag": tag, "name": name, "ok": False, "kind": "format",
                    "errors": "your answer had no body block: one ```rattle block that starts with `{` and ends "
                              "with the matching `}` was expected", "s": 0}
        hits = [w for k, w in LINT if k in block]
        (d / "src").mkdir(parents=True)
        shutil.copy(SKELETON / "BUILD.bazel", d / "BUILD.bazel")
        (d / "src/lib.rt").write_text(P.splice(self.concept, {name: block}))
        (d / "body.rt").write_text(block + "\n")
        t0 = now()
        p = subprocess.run(["nice", "-n", "10", str(CHECK), str(d)], env={**os.environ, "FAST": "1"},
                           capture_output=True, text=True)
        s = round(now() - t0, 2)
        out = p.stdout + p.stderr
        (d / "check.log").write_text(out)
        if p.returncode != 0:
            errs = "\n".join(l for l in out.splitlines() if not l.startswith("check.sh:"))
            return {"tag": tag, "name": name, "ok": False, "kind": "check", "errors": errs[:4000], "s": s}
        if hits:
            return {"tag": tag, "name": name, "ok": False, "kind": "lint", "s": s,
                    "errors": "check.sh passed, but the body uses " + ", ".join(hits)
                              + ", which panics and aborts the program (TASK.md: no function may panic on any input)"}
        return {"tag": tag, "name": name, "ok": True, "kind": "ok", "errors": "", "s": s}

    def check_many(self, label, items):
        """items: list of (tag, name, block). FAST check.sh on each copy, CHECK_JOBS at once."""
        t0 = now()
        with cf.ThreadPoolExecutor(CHECK_JOBS) as ex:
            res = list(ex.map(lambda it: self.check_one(*it), items))
        wall = round(now() - t0, 2)
        for r in res:
            self.checks.append({"label": label, **{k: r[k] for k in ("tag", "name", "ok", "kind", "s")}})
            self.log("check", label=label, **r)
        bad = [r for r in res if not r["ok"]]
        print(f"[{self.name}] check {label}: {len(res)} copies, {len(bad)} failed "
              f"({', '.join(r['tag'] + ':' + r['kind'] for r in bad)}) in {wall} s", flush=True)
        return res

    # ---------------------------------------------------------------------------------------- modes
    def run_fork(self, samples=1, temperature=0.0):
        kw = {"temperature": temperature} if temperature == 0 else {"temperature": temperature, "top_p": 0.8, "top_k": 20}
        # One branch per (function, sample): its conversation after the shared prefix.
        branches = [{"name": n, "sample": j, "cont": P.fork_suffix(n)} for n in P.NAMES for j in range(samples)]
        chosen = {}
        live = list(range(len(branches)))
        for rnd in range(self.rounds + 1):
            t0 = now()
            texts = self.generate(f"r{rnd}", [branches[i]["cont"] for i in live], max_tokens=1500, **kw)
            self.phase(f"gen r{rnd}", t0)
            items = []
            for i, text in zip(live, texts):
                b = branches[i]
                b["answer"], b["block"] = text, P.parse_block(text)
                items.append((f"{b['name'].replace('::', '__')}-s{b['sample']}-r{rnd}", b["name"], b["block"]))
            t0 = now()
            res = self.check_many(f"r{rnd}", items)
            self.phase(f"check r{rnd}", t0)
            for i, r in zip(live, res):
                branches[i]["result"] = r
            # The first passing sample (lowest index) per function wins.
            for n in P.NAMES:
                if n in chosen:
                    continue
                ok = [branches[i] for i in live if branches[i]["name"] == n and branches[i]["result"]["ok"]]
                if ok:
                    best = min(ok, key=lambda b: b["sample"])
                    chosen[n] = {"block": best["block"], "round": rnd, "sample": best["sample"]}
            live = [i for i in live if branches[i]["name"] not in chosen]
            if not live or rnd == self.rounds:
                break
            for i in live:
                b = branches[i]
                b["cont"] = b["cont"] + P.repair_turn(b["name"], b["answer"], b["result"]["errors"])
        return chosen

    def run_serial(self):
        cont = P.serial_suffix()
        chosen, last = {}, {}
        for rnd in range(self.rounds + 1):
            t0 = now()
            text = self.generate(f"r{rnd}", [cont], max_tokens=12000, temperature=0.0)[0]
            self.phase(f"gen r{rnd}", t0)
            got = P.parse_serial(text)
            want = [n for n in P.NAMES if n not in chosen]
            items = [(f"{n.replace('::', '__')}-r{rnd}", n, got.get(n)) for n in want]
            t0 = now()
            res = self.check_many(f"r{rnd}", items)
            self.phase(f"check r{rnd}", t0)
            fails = {}
            for n, r in zip(want, res):
                if r["ok"]:
                    chosen[n] = {"block": got[n], "round": rnd, "sample": 0}
                else:
                    fails[n] = r["errors"] if n in got else "no `### " + n + "` block was in your answer"
            if not fails or rnd == self.rounds:
                break
            cont = cont + P.serial_repair_turn(text, fails)
        return chosen

    # ----------------------------------------------------------------------------------------- merge
    def finish(self, chosen, t_start):
        t0 = now()
        crate = self.dir / "kvmap"
        (crate / "src").mkdir(parents=True)
        shutil.copy(SKELETON / "BUILD.bazel", crate / "BUILD.bazel")
        (crate / "src/lib.rt").write_text(P.splice(self.concept, {n: c["block"] for n, c in chosen.items()}))
        p = subprocess.run(["nice", "-n", "10", str(CHECK), str(crate)], capture_output=True, text=True)
        (self.dir / "full-check.log").write_text(p.stdout + p.stderr)
        full_ok = p.returncode == 0
        self.phase("full check (merged)", t0)
        gen_wall = now() - t_start
        unfilled = [n for n in P.NAMES if n not in chosen]
        return full_ok, unfilled, gen_wall


def ledger(run, what, seconds, note=""):
    f = HERE / "ledger.tsv"
    with open(f, "a") as fh:
        fh.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), run, what, "H100+4c+32GiB", "%.1f" % seconds,
                            "%.4f" % (seconds * RATE), note]) + "\n")


def spent():
    f = HERE / "ledger.tsv"
    if not f.exists():
        return 0.0
    # The estimate lines; a "billing" line records what Modal actually billed, and is not added.
    return sum(float(l.split("\t")[5]) for l in f.read_text().splitlines()[1:]
               if l.strip() and l.split("\t")[1] != "billing")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--mode", choices=["fork", "serial", "fork3"], required=True)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--budget", type=float, default=6.0)
    ap.add_argument("--no-eval", action="store_true")
    a = ap.parse_args()
    if spent() > a.budget - 0.5:
        sys.exit(f"ledger at ${spent():.2f}: too close to the ${a.budget} budget")
    run = Run(a.run, a.mode, a.rounds)
    t_start = now()
    run.coder.flush.remote()  # every run pays its own prefill: the radix cache starts empty
    run.phase("flush cache", t_start)
    # The shared prefix, prefilled once into the radix cache before any branch starts. (SGLang
    # 0.5.19's frontend fork did not commit a plain-text prefix by itself: in a 2-branch smoke test
    # its commit took 1 ms and the two branches prefilled the prefix concurrently, 0 and 8192 of
    # 10457 tokens cached.) One branch of the prefix alone, 1 token: what fork's commit should do.
    t0 = now()
    run.generate("prefix", [""], max_tokens=1)
    run.phase("prefill prefix", t0)
    t_gen = now()
    if a.mode == "fork":
        chosen = run.run_fork(1, 0.0)
    elif a.mode == "fork3":
        chosen = run.run_fork(3, 0.7)
    else:
        chosen = run.run_serial()
    full_ok, unfilled, _ = run.finish(chosen, t_gen)
    gpu_wall = now() - t_start
    ledger(a.run, "run (flush to merged check)", gpu_wall)
    summary = {
        "run": a.run, "mode": a.mode, "phases": run.phases, "wall_s_total": round(gpu_wall, 2),
        "wall_s_gen_and_checks": round(sum(d for n, d in run.phases if n.startswith(("gen", "check"))), 2),
        "wall_s_gen": round(sum(d for n, d in run.phases if n.startswith("gen")), 2),
        "wall_s_checks": round(sum(d for n, d in run.phases if n.startswith("check")), 2),
        "gens": [{k: v for k, v in g.items() if k not in ("per_branch",)} for g in run.gens],
        "prefilled_tokens": sum(g["prefilled_tokens"] for g in run.gens),
        "prompt_tokens": sum(g["prompt_tokens"] for g in run.gens),
        "cached_tokens": sum(g["cached_tokens"] for g in run.gens),
        "decode_tokens": sum(g["decode_tokens"] for g in run.gens),
        "check_runs": len(run.checks), "check_failures": sum(1 for c in run.checks if not c["ok"]),
        "check_failures_by_kind": {k: sum(1 for c in run.checks if c["kind"] == k) for k in ("check", "lint", "format")},
        "repair_rounds": max((c["round"] for c in chosen.values()), default=0) if not unfilled else a.rounds,
        "chosen": {n: {"round": c["round"], "sample": c["sample"]} for n, c in chosen.items()},
        "unfilled": unfilled, "full_check_ok": full_ok, "modal_dollars_run": round(gpu_wall * RATE, 4),
    }
    if not a.no_eval:
        t0 = now()
        # x86 (Modal), as for arms A-C and every other D run: W8.4/READY appeared mid-session and
        # would switch eval.sh to the arm64 path.
        p = subprocess.run([str(EVAL), str(run.dir / "kvmap")], capture_output=True, text=True,
                           env={**os.environ, "EVAL_TARGET": os.environ.get("EVAL_TARGET", "x86")})
        (run.dir / "eval.log").write_text(p.stdout + p.stderr)
        m = re.search(r"kvmap tests: (\d+) of (\d+) passed", p.stdout)
        summary["eval_exit"] = p.returncode
        summary["eval_passed"] = f"{m.group(1)}/{m.group(2)}" if m else None
        summary["eval_result"] = (re.findall(r"RESULT (.*)", p.stdout) or [None])[-1]
        summary["eval_fails"] = re.findall(r"FAILED check (.*)", p.stdout)
        summary["eval_s"] = round(now() - t0, 1)
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: summary[k] for k in summary if k not in ("gens", "phases")}, indent=1))


if __name__ == "__main__":
    main()
