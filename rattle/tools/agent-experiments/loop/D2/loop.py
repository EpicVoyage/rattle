"""D2's loop on the Mac: draft bodies on Modal (one shared prefix, many branches in one batch), check
each with check.sh FAST=1 + the no-panic lint, repair (chain or tree), select (first, majority, or
generated behaviour tests), merge, full check, and (optionally) score with eval.sh.

    MODAL_PROFILE=rattle nice -n 10 /Volumes/StorSSD/modal-venv/bin/python loop.py RUN [options]

Options (see --help): --model qwen|oss, --n (samples per function at draft time), --temp,
--repair chain|tree, --k (tree width), --rounds, --select first|majority|tests, --tests (cases per
test branch), --test-branches, --constrain, --target arm64|x86, --task DIR, --no-eval.

The variants of the round-2 brief:
  baseline   --n 1 --repair chain --select first                  (round 1's D-fork)
  V1 tree    --n 1 --repair tree --k 4
  V2 sample  --n 8 --temp 0.7 --select majority
  V3 tests   --n 8 --temp 0.7 --select tests
  V4 regex   --n 1 --constrain
Everything of a run goes to runs/RUN/: events.jsonl, branches/, the crate, summary.json, eval.log.
The hidden tests (exp1/private) are never read here; eval.sh alone uses them, after the loop.
"""

import argparse
import collections
import concurrent.futures as cf
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time

import modal

import behave
import prompt as P
import task as T

HERE = pathlib.Path(__file__).resolve().parent
APP = "rattle-exp1-armD2"
CHECK_JOBS = 4

GPU_RATE = 4.29 / 3600  # `modal billing rates`, 2026-12-19 (as arm D)
CORE_RATE = 0.0473 / 3600
GIB_RATE = 0.008 / 3600
RATE = GPU_RATE + 4 * CORE_RATE + 32 * GIB_RATE  # the container: H100, 4 cores, 32 GiB

LINT = [("todo!", "todo!"), ("unimplemented!", "unimplemented!"), ("panic!", "panic!"),
        (".unwrap()", "unwrap()"), (".expect(", "expect()"), ("unreachable!", "unreachable!"),
        ("assert!", "assert!"), ("assert_eq!", "assert_eq!")]


def now():
    return time.time()


def ledger(run, what, seconds, note=""):
    f = HERE / "ledger.tsv"
    with open(f, "a") as fh:
        fh.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), run, what, "H100+4c+32GiB", "%.1f" % seconds,
                            "%.4f" % (seconds * RATE), note]) + "\n")


def spent():
    f = HERE / "ledger.tsv"
    if not f.exists():
        return 0.0
    return sum(float(l.split("\t")[5]) for l in f.read_text().splitlines()[1:]
               if l.strip() and l.split("\t")[1] != "billing")


def coder_for(model):
    if os.environ.get("D2_FAKE"):
        import fake
        return fake.FakeCoder()
    return modal.Cls.from_name(APP, "CoderOSS" if model == "oss" else "Coder")()


class Run:
    def __init__(self, name, a):
        self.name, self.a = name, a
        self.task = T.Task(a.task)
        self.dir = pathlib.Path(a.runs_dir or HERE / "runs") / name
        if self.dir.exists():
            sys.exit(f"{self.dir} exists")
        (self.dir / "branches").mkdir(parents=True)
        self.events = open(self.dir / "events.jsonl", "a")
        self.fmt = P.fmt_for("harmony" if a.model == "oss" else "chatml")
        self.pr = P.Prompts(self.task, self.fmt)
        (self.dir / "prefix.txt").write_text(self.pr.prefix)
        self.coder = coder_for(a.model)
        self.regex = P.body_regex() if a.constrain else None
        self.phases, self.gens, self.checks = [], [], []
        self.cache = {}  # (name, normalized body) -> check result
        self.cache_hits = 0
        self.lock = threading.Lock()
        self.branch_counts = collections.Counter()
        self.seen = collections.defaultdict(set)
        self.ystats = collections.Counter()
        self.max_tokens = a.max_tokens or (6000 if a.model == "oss" else 1500)

    def log(self, event, **kw):
        with self.lock:
            self.events.write(json.dumps({"event": event, "t": round(now(), 3), **kw}) + "\n")
            self.events.flush()

    def phase(self, name, t0):
        d = round(now() - t0, 2)
        self.phases.append((name, d))
        print(f"[{self.name}] {name}: {d} s", flush=True)
        return d

    # ------------------------------------------------------------------------------- generation
    def params(self, temp, constrained=False):
        p = {"max_new_tokens": self.max_tokens, "temperature": temp}
        if temp > 0:
            p.update(top_p=0.8, top_k=20) if self.a.model == "qwen" else p.update(top_p=1.0)
        if self.a.model == "oss":
            p["skip_special_tokens"] = False
        if constrained and self.regex:
            p["regex"] = self.regex
        return p

    def generate(self, label, branches):
        """branches: list of dicts with 'cont' and 'params'. One batched request."""
        t0 = now()
        r = self.coder.gen.remote([b["cont"] for b in branches], [b["params"] for b in branches], self.pr.prefix)
        wall = now() - t0
        m = r["meta"]
        g = {"label": label, "branches": len(branches), "mac_wall_s": round(wall, 3), "container_wall_s": r["wall_s"],
             "prompt_tokens": sum(x.get("prompt_tokens") or 0 for x in m),
             "cached_tokens": sum(x.get("cached_tokens") or 0 for x in m),
             "decode_tokens": sum(x.get("completion_tokens") or 0 for x in m),
             "decode_tokens_max": max((x.get("completion_tokens") or 0) for x in m),
             "finish": collections.Counter(str((x.get("finish_reason") or {}).get("type")) for x in m),
             "kinds": collections.Counter(b["kind"] for b in branches)}
        g["prefilled_tokens"] = g["prompt_tokens"] - g["cached_tokens"]
        self.gens.append(g)
        for b in branches:
            self.branch_counts[b["kind"]] += 1
        self.log("gen", **g, per_branch=m, texts=r["texts"], tags=[b.get("tag") for b in branches])
        print(f"[{self.name}] gen {label}: {len(branches)} branches {dict(g['kinds'])}, {g['decode_tokens']} decode "
              f"(max {g['decode_tokens_max']}), prompt {g['prompt_tokens']} cached {g['cached_tokens']}, "
              f"container {r['wall_s']} s, mac {g['mac_wall_s']} s", flush=True)
        return r["texts"]

    # ----------------------------------------------------------------------------------- checks
    def check_one(self, tag, name, block):
        if block is None:
            return {"tag": tag, "name": name, "ok": False, "kind": "format", "s": 0, "cached": False,
                    "errors": "your answer had no body block: one ```rattle block that starts with `{` and ends "
                              "with the matching `}` was expected"}
        key = (name, P.normalize(block))
        with self.lock:
            if key in self.cache:
                self.cache_hits += 1
                return {**self.cache[key], "tag": tag, "cached": True}
        d = self.dir / "branches" / tag
        d.mkdir(parents=True)
        self.task.write_crate(d, {name: block})
        (d / "body.rt").write_text(block + "\n")
        t0 = now()
        if self.a.checker == "arm64":
            # the native arm64 compiler's object step (type + borrow check) against its own aarch64 std
            L = behave.TARGETS["arm64"]["lib"]
            cmd = ["nice", "-n", "10", str(behave.TARGETS["arm64"]["cc"]), "object", "--library-crates", behave.LIBS,
                   "--target", "aarch64-macos", "--crate-name", self.task.crate, "--output", str(d / "obj"),
                   "--interface", f"{L}/core.interface", "--codegen-interface", f"{L}/core.codegen-interface",
                   "--interface", f"{L}/std.interface", "--codegen-interface", f"{L}/std.codegen-interface",
                   "--baseline", "src/lib.rt"]
            p = subprocess.run(cmd, capture_output=True, text=True, cwd=str(d))
        else:
            p = subprocess.run(["nice", "-n", "10", str(self.task.check), str(d)], env={**os.environ, "FAST": "1"},
                               capture_output=True, text=True)
        s = round(now() - t0, 2)
        out = p.stdout + p.stderr
        (d / "check.log").write_text(out)
        hits = [w for k, w in LINT if k in block]
        # TASK.md's constraint rules, which check.sh applies before compiling and the direct arm64
        # object step does not (cfg-C6-1's final crate had `unsafe` bodies that FAST checks passed)
        hits += [w for w in ("unsafe", "extern") if re.search(r"\b" + w + r"\b", block)]
        if p.returncode != 0:
            errs = "\n".join(l for l in out.splitlines() if not l.startswith("check.sh:"))
            r = {"ok": False, "kind": "check", "errors": errs[:4000], "s": s}
        elif hits:
            r = {"ok": False, "kind": "lint", "s": s,
                 "errors": "check.sh passed, but the body uses " + ", ".join(hits)
                           + ", which panics and aborts the program (the spec: no function may panic on any input)"}
        else:
            r = {"ok": True, "kind": "ok", "errors": "", "s": s}
        r.update(tag=tag, name=name, cached=False)
        with self.lock:
            self.cache[key] = r
            self.checks.append({k: r[k] for k in ("tag", "name", "ok", "kind", "s")})
        return r

    def check_many(self, label, items):
        t0 = now()
        with cf.ThreadPoolExecutor(CHECK_JOBS) as ex:
            res = list(ex.map(lambda it: self.check_one(*it), items))
        for r in res:
            self.log("check", label=label, **r)
        bad = [r for r in res if not r["ok"]]
        fresh = sum(1 for r in res if not r["cached"])
        print(f"[{self.name}] check {label}: {len(res)} candidates, {fresh} checked, {len(bad)} failed "
              f"({collections.Counter(r['kind'] for r in bad)}) in {round(now() - t0, 2)} s", flush=True)
        return res

    # ------------------------------------------------------------------------------------- loop
    def body_branch(self, name, j, temp, rnd=0):
        return {"kind": "body", "name": name, "sample": j, "round": rnd, "cont": self.pr.body(name),
                "params": self.params(temp, constrained=True), "tag": f"{name.replace('::', '__')}-s{j}-r{rnd}"}

    def run(self):
        a = self.a
        names = self.task.names
        temp0 = 0.0 if a.n == 1 else a.temp
        branches = [self.body_branch(n, j, temp0) for n in names for j in range(a.n)]
        test_branches = []
        if a.select == "tests":
            for n in names:
                for j in range(a.test_branches):
                    test_branches.append({"kind": "tests", "name": n, "sample": j, "cont": self.pr.tests(n, a.tests),
                                          "params": self.params(a.test_temp), "tag": f"tests-{n}-{j}"})
        cands = {n: [] for n in names}  # passing candidates: dicts with block, round, sample, norm
        allb = []
        live = branches
        t_round = now()
        texts = self.generate("r0", live + test_branches)
        self.phase("gen r0", t_round)
        tests_thread = None
        if test_branches:
            ttexts = texts[len(live):]
            texts = texts[:len(live)]
            tests_thread = cf.ThreadPoolExecutor(1).submit(self.prepare_tests, test_branches, ttexts)
        rnd = 0
        while True:
            items = []
            for b, text in zip(live, texts):
                b["answer"] = text
                b["block"] = P.parse_block(self.fmt.final(text))
                items.append((b["tag"], b["name"], b["block"]))
            t0 = now()
            res = self.check_many(f"r{rnd}", items)
            self.phase(f"check r{rnd}", t0)
            for b, r in zip(live, res):
                b["result"] = r
                allb.append(b)
                if r["ok"]:
                    cands[b["name"]].append({"block": b["block"], "round": rnd, "sample": b["sample"],
                                             "norm": P.normalize(b["block"]), "tag": b["tag"]})
            failing = [n for n in names if not cands[n]]
            if not failing or rnd == a.rounds:
                break
            rnd += 1
            if a.ycomb:
                live = self.y_repairs(rnd, live, failing)
            else:
                live = self.repairs(rnd, [b for b in live if b["name"] in failing])
            if not live:
                break
            t0 = now()
            texts = self.generate(f"r{rnd}", live)
            self.phase(f"gen r{rnd}", t0)
        self.rounds_used = rnd
        tests = None
        if tests_thread is not None:
            t0 = now()
            tests = tests_thread.result()
            self.phase("tests ready (wait)", t0)
        chosen = self.select(cands, tests)
        if a.ycomb and tests and a.brounds > 0:
            chosen = self.behaviour_repair(chosen, tests)
        return chosen, cands

    # ------------------------------------------------------------------ the Y-combinator rules
    def measure(self, b):
        """(compile errors, failing generated tests, lint hits); tests are 0 in the compile phase."""
        r = b["result"]
        if r["kind"] == "format":
            return (99, 0, 99)
        if r["kind"] == "check":
            m = re.search(r"found (\d+) errors", r["errors"])
            n = int(m.group(1)) if m else max(1, len(re.findall(r"^error", r["errors"], re.M)))
            return (n, 0, sum(b["block"].count(k) for k, _ in LINT))
        return (0, 0, sum(b["block"].count(k) for k, _ in LINT))

    def y_child(self, rnd, chain, src, k, temp):
        name = src["name"]
        cont = src["cont"] + self.pr.repair(name, self.fmt.carry(src["answer"]), src["result"]["errors"])
        return {"kind": "repair", "name": name, "sample": chain["id"] * 100 + k, "round": rnd, "cont": cont,
                "params": self.params(temp, constrained=True), "chain": chain["id"],
                "tag": f"{name.replace('::', '__')}-y{chain['id']}k{k}-r{rnd}"}

    def y_repairs(self, rnd, live, failing):
        """Rule 1 (cycle): a body whose normalized text was already generated for this function stops
        its chain; the chain forks K branches at temperature from its last state that compiled.
        Rule 2 (measure): a round is kept only if it lowers (compile errors, failing tests, lint);
        otherwise it is discarded and the chain forks K branches at temperature from its kept state."""
        a = self.a
        st = self.ystats
        if rnd == 1:  # chains from the drafts of the failing functions
            self.chains = {}
            for b in live:
                self.seen[b["name"]].add(P.normalize(b["block"]))
            for n in failing:
                bs = sorted([b for b in live if b["name"] == n], key=self.measure)
                picked, keys = [], set()
                for b in bs:
                    key = P.normalize(b["block"])
                    if key not in keys:
                        keys.add(key)
                        picked.append(b)
                    if len(picked) == a.parents:
                        break
                for b in picked:
                    cid = len(self.chains)
                    self.chains[cid] = {"id": cid, "name": n, "kept": b, "lastc": b if self.measure(b)[0] == 0 else None,
                                        "mode": "greedy" if b["params"]["temperature"] == 0 else "temp", "trace": []}
        else:
            by = collections.defaultdict(list)
            for b in live:
                by[b["chain"]].append(b)
            for cid, ch in by.items():
                c = self.chains[cid]
                fresh, cyc = [], []
                for x in ch:
                    key = P.normalize(x["block"])
                    (cyc if key is not None and key in self.seen[x["name"]] else fresh).append(x)
                for x in ch:
                    self.seen[x["name"]].add(P.normalize(x["block"]))
                km = self.measure(c["kept"])
                dec = sorted([x for x in fresh if self.measure(x) < km], key=self.measure)
                st["repeats"] += len(cyc)
                if dec:
                    c["kept"] = dec[0]
                    if self.measure(dec[0])[0] == 0:
                        c["lastc"] = dec[0]
                    c["mode"] = "greedy" if c["mode"] == "greedy" or a.n == 1 else "temp"
                    st["kept"] += 1
                    st["discarded"] += len(fresh) - 1
                    c["trace"].append(("kept", rnd - 1, self.measure(dec[0])))
                else:
                    st["discarded"] += len(fresh)
                    if cyc:
                        st["cycles"] += 1
                        c["mode"] = "fork_lastc"
                        c["trace"].append(("cycle", rnd - 1, [self.measure(x) for x in ch]))
                    else:
                        st["no_decrease"] += 1
                        c["mode"] = "fork_kept"
                        c["trace"].append(("discard", rnd - 1, [self.measure(x) for x in ch]))
        out = []
        for c in self.chains.values():
            if c["name"] not in failing:
                continue
            if c["mode"] == "greedy":
                out.append(self.y_child(rnd, c, c["kept"], 0, 0.0))
            elif c["mode"] == "temp":
                out.append(self.y_child(rnd, c, c["kept"], 0, a.temp))
            else:
                src = c["lastc"] if c["mode"] == "fork_lastc" and c["lastc"] is not None else c["kept"]
                st["forks"] += 1
                out += [self.y_child(rnd, c, src, k, a.repair_temp) for k in range(a.k)]
        return out

    def behaviour_repair(self, chosen, tests):
        """The measure's middle term: a function whose chosen body fails some of its own generated
        tests gets repair rounds with those tests as the message. A round is kept only if the
        body still checks and lints clean and fails fewer of its own tests, with no other test
        newly failing; otherwise discarded (the next round forks K at temperature from the kept body)."""
        a = self.a
        t0 = now()
        st = self.bstats = {"functions": 0, "rounds": 0, "children": 0, "kept": 0, "discarded": 0,
                            "repeats": 0, "fixed": [], "trace": {}}
        cur = {n: c["block"] for n, c in chosen.items()}
        passed = self.final_passed
        own = {n: [t for t in tests if t[1] == n] for n in cur}
        fails = lambda n, p: sum(1 for t in own[n] if not p.get(t[0]))
        todo = {n: {"block": cur[n], "mode": "greedy"} for n in cur if own[n] and fails(n, passed) > 0}
        st["functions"] = len(todo)
        for rnd in range(1, a.brounds + 1):
            todo = {n: s for n, s in todo.items() if fails(n, passed) > 0}
            if not todo:
                break
            st["rounds"] += 1
            kids = []
            for n, s in todo.items():
                bad = [t for t in own[n] if not passed.get(t[0])]
                msg = (f"check.sh passes on this body of `{n}`, but these generated test cases of `{n}` fail (each "
                       "is the body of a `fn() -> bool` that should return `true`):\n\n"
                       + "\n\n".join("```rattle\n" + t[2] + "\n```" for t in bad[:4])
                       + f"\n\nA test may itself be wrong: change the body only where the doc comment of `{n}` "
                       f"agrees with the test. Write the body of `{n}` again, in the same format (one ```rattle "
                       "block, only the `{ ... }` that replaces `{ todo!() }`).")
                prev = ("<|channel|>final<|message|>" if self.fmt.name == "harmony" else "") + "```rattle\n" + s["block"] + "\n```"
                cont = self.pr.body(n) + self.fmt.turn(prev, msg)
                k_n, temp = (1, 0.0) if s["mode"] == "greedy" else (a.k, a.repair_temp)
                for k in range(k_n):
                    kids.append({"kind": "brepair", "name": n, "sample": k, "round": rnd, "cont": cont,
                                 "params": self.params(temp, constrained=True),
                                 "tag": f"{n.replace('::', '__')}-b{k}-r{rnd}"})
            tg = now()
            texts = self.generate(f"b{rnd}", kids)
            self.phase(f"gen b{rnd}", tg)
            for b, text in zip(kids, texts):
                b["answer"], b["block"] = text, P.parse_block(self.fmt.final(text))
            tc = now()
            res = self.check_many(f"b{rnd}", [(b["tag"], b["name"], b["block"]) for b in kids])
            self.phase(f"check b{rnd}", tc)
            st["children"] += len(kids)
            ok = []
            for b, r in zip(kids, res):
                key = P.normalize(b["block"])
                if key is not None and key in self.seen[b["name"]]:
                    st["repeats"] += 1
                self.seen[b["name"]].add(key)
                if r["ok"] and key != P.normalize(todo[b["name"]]["block"]):
                    ok.append(b)
            tb = now()

            def one(b):
                bodies = dict(cur)
                bodies[b["name"]] = b["block"]
                return b, behave.run_tests(self.builder, self.dir / "bt" / ("b-" + b["tag"]), bodies, tests)

            with cf.ThreadPoolExecutor(CHECK_JOBS) as ex:
                runs = list(ex.map(one, ok))
            self.phase(f"tests b{rnd}", tb)
            best = {}
            for b, r in runs:
                n = b["name"]
                p = r["passed"]
                newly = [t for t in tests if t[1] != n and passed.get(t[0]) and not p.get(t[0])]
                if fails(n, p) < fails(n, passed) and not newly:
                    if n not in best or fails(n, p) < fails(n, best[n][1]):
                        best[n] = (b, p)
            for n in list(todo):
                tr = st["trace"].setdefault(n, [])
                if n in best:
                    b, p = best[n]
                    tr.append(("kept", rnd, fails(n, passed), fails(n, p)))
                    cur[n] = b["block"]
                    chosen[n] = dict(chosen[n], block=b["block"], round=f"b{rnd}", sample=b["sample"], tag=b["tag"])
                    passed = {**passed, **p}
                    st["kept"] += 1
                    if fails(n, p) == 0:
                        st["fixed"].append(n)
                        del todo[n]
                        continue
                    todo[n] = {"block": b["block"], "mode": "greedy"}
                else:
                    st["discarded"] += 1
                    tr.append(("discard", rnd, fails(n, passed)))
                    todo[n]["mode"] = "fork"
        st["s"] = round(now() - t0, 2)
        print(f"[{self.name}] behaviour repair: {st}", flush=True)
        return chosen

    def repairs(self, rnd, failed):
        """The next round's branches, from the failing branches of the functions with no pass."""
        a = self.a
        out = []
        if a.repair == "chain":
            for b in failed:
                c = dict(b)
                c["cont"] = b["cont"] + self.pr.repair(b["name"], self.fmt.carry(b["answer"]), b["result"]["errors"])
                c["round"], c["tag"] = rnd, f"{b['name'].replace('::', '__')}-s{b['sample']}-r{rnd}"
                c["kind"] = "repair"
                out.append(c)
            return out
        # tree: per function, up to `parents` failing branches with distinct first error lines,
        # each forked into K children at temperature 0.7 from its own context + error.
        by_fn = collections.defaultdict(list)
        for b in failed:
            by_fn[b["name"]].append(b)
        for name, bs in by_fn.items():
            seen, parents = set(), []
            for b in bs:
                key = (b["result"]["kind"], first_error(b["result"]["errors"]))
                if key not in seen:
                    seen.add(key)
                    parents.append(b)
                if len(parents) == a.parents:
                    break
            for pi, b in enumerate(parents):
                cont = b["cont"] + self.pr.repair(name, self.fmt.carry(b["answer"]), b["result"]["errors"])
                for k in range(a.k):
                    s = b["sample"] * 100 + pi * 10 + k
                    out.append({"kind": "repair", "name": name, "sample": s, "round": rnd, "cont": cont,
                                "params": self.params(a.repair_temp, constrained=True),
                                "tag": f"{name.replace('::', '__')}-s{b['sample']}p{pi}k{k}-r{rnd}"})
        return out

    # -------------------------------------------------------------------------------- selection
    def select(self, cands, tests):
        a = self.a
        chosen = {}
        self.votes = {}
        for n, cs in cands.items():
            if not cs:
                continue
            groups = collections.OrderedDict()
            for c in sorted(cs, key=lambda c: (c["round"], c["sample"])):
                groups.setdefault(c["norm"], []).append(c)
            self.votes[n] = [len(g) for g in groups.values()]
            if a.select == "first":
                chosen[n] = sorted(cs, key=lambda c: (c["round"], c["sample"]))[0]
            else:  # majority (also the base for tests): the largest group, ties -> earliest
                best = max(groups.values(), key=lambda g: len(g))
                chosen[n] = dict(best[0], votes=len(best))
            chosen[n]["groups"] = list(groups.values())
        if a.select == "tests" and tests:
            chosen = self.select_by_tests(chosen, tests)
        return chosen

    def prepare_tests(self, test_branches, texts):
        """Parse the generated tests, compile them against the concept, drop the ones that fail."""
        t0 = now()
        tests, seen, dups = [], set(), 0
        for b, text in zip(test_branches, texts):
            for blk in P.parse_blocks(self.fmt.final(text))[: self.a.tests]:
                key = (b["name"], P.normalize(blk))
                if key in seen:  # the same test twice (two branches often agree): keep one
                    dups += 1
                    continue
                seen.add(key)
                tests.append((len(tests), b["name"], blk))
        self.builder = behave.Builder(self.task, self.a.target, self.dir / "bt")
        keep, dropped, compiles = behave.filter_tests(self.builder, self.dir / "bt/filter", tests)
        info = {"generated": len(tests) + dups, "duplicates": dups, "kept": len(keep), "dropped": len(dropped), "compiles": compiles,
                "per_function": dict(collections.Counter(t[1] for t in keep)), "s": round(now() - t0, 2)}
        self.tests_info = info
        self.log("tests", **info, tests=tests, dropped_tests=dropped)
        (self.dir / "bt/tests.json").write_text(json.dumps({"kept": keep, "dropped": dropped, "all": tests}, indent=1))
        print(f"[{self.name}] tests: {info}", flush=True)
        return keep

    def select_by_tests(self, chosen, tests):
        """Base = the majority body of every function; for each function with more than one distinct
        passing body, build the base with that function swapped to each alternative, run all tests,
        and keep the alternative that passes the most (ties -> more votes -> earlier)."""
        t0 = now()
        base = {n: c["block"] for n, c in chosen.items()}
        jobs = [("base", None, None)]
        for n, c in chosen.items():
            for gi, g in enumerate(c["groups"]):
                if g[0]["norm"] != c["norm"]:
                    jobs.append((f"{n.replace('::', '__')}-g{gi}", n, g))

        def one(job):
            tag, n, g = job
            bodies = dict(base)
            if n:
                bodies[n] = g[0]["block"]
            r = behave.run_tests(self.builder, self.dir / "bt" / tag, bodies, tests)
            return tag, n, g, r

        with cf.ThreadPoolExecutor(CHECK_JOBS) as ex:
            results = list(ex.map(one, jobs))
        score = {}
        for tag, n, g, r in results:
            score[tag] = sum(r["passed"].values())
            self.log("assembly", tag=tag, name=n, passed=r["passed"], dead=r["dead"], times=r["times"],
                     built=r["built"], log=r.get("log"))
        base_score = score["base"]
        self.final_passed = [r for tag, *_, r in results if tag == "base"][0]["passed"]
        procs = sum(r["procs"] for *_, r in results)
        changed = {}
        for n, c in chosen.items():
            best_g, best_s = None, base_score
            for tag, m, g, r in results:
                if m == n and score[tag] > best_s:
                    best_g, best_s = g, score[tag]
            if best_g is not None:
                chosen[n] = dict(best_g[0], votes=len(best_g), groups=c["groups"])
                changed[n] = {"from_votes": c.get("votes"), "to_votes": len(best_g), "score": [base_score, best_s]}
        final = None
        if changed:  # the final assembly's score, for the record
            r = behave.run_tests(self.builder, self.dir / "bt/final", {n: c["block"] for n, c in chosen.items()}, tests)
            final = sum(r["passed"].values())
            self.final_passed = r["passed"]
            procs += r["procs"]
        self.select_info = {"assemblies": len(results) + (1 if changed else 0), "tests": len(tests),
                            "test_runs": (len(results) + (1 if changed else 0)) * len(tests),
                            "processes": procs, "base_score": base_score, "final_score": final, "changed": changed,
                            "built_fail": [t for t, _, _, r in results if not r["built"]],
                            "times_mean": {k: round(sum(r["times"].get(k, 0) for *_, r in results) / len(results), 3)
                                           for k in ("object", "link", "maclink", "run", "total")},
                            "s": round(now() - t0, 2)}
        if self.a.measure_x86 and self.a.target == "arm64":
            self.select_info["x86"] = self.measure_x86(jobs, base, tests, {t: s for t, s in score.items()})
        self.phase("select by tests", t0)
        print(f"[{self.name}] select: {self.select_info}", flush=True)
        return chosen

    def measure_x86(self, jobs, base, tests, arm_score):
        """The same assemblies built for x86-64 and run in the warm Modal container, one process per
        test: wall time and agreement with the arm64 results."""
        t0 = now()
        B = behave.Builder(self.task, "x86", self.dir / "bt-x86")
        built = []

        def one(job):
            tag, n, g = job
            bodies = dict(base)
            if n:
                bodies[n] = g[0]["block"]
            d = B.work / tag
            B.write_program(d, bodies, tests)
            prog, log, times = B.build(d)
            return tag, prog, times

        with cf.ThreadPoolExecutor(CHECK_JOBS) as ex:
            built = list(ex.map(one, jobs))
        t_build = now() - t0
        elves = [(tag, pathlib.Path(p).read_bytes(), [{"BT_START": str(i), "BT_STOP": str(i + 1)} for i in range(len(tests))])
                 for tag, p, _ in built if p]
        t1 = now()
        r = self.coder.run_elves.remote(elves, 5)
        t_run = now() - t1
        agree = 0
        for (tag, _, _), runs in zip([b for b in built if b[1]], r["runs"]):
            passed, dead = behave.read_remote(tests, runs)
            agree += int(sum(passed.values()) == arm_score.get(tag))
        return {"build_s": round(t_build, 2), "remote_call_s": round(t_run, 2), "container_run_s": r["wall_s"],
                "programs": len(elves), "processes": len(elves) * len(tests), "score_agree": agree}

    # ------------------------------------------------------------------------------------ merge
    def finish(self, chosen):
        t0 = now()
        crate = self.dir / self.task.crate
        crate.mkdir()
        self.task.write_crate(crate, {n: c["block"] for n, c in chosen.items()})
        p = subprocess.run(["nice", "-n", "10", str(self.task.check), str(crate)], capture_output=True, text=True)
        (self.dir / "full-check.log").write_text(p.stdout + p.stderr)
        self.phase("full check (merged)", t0)
        return p.returncode == 0


def first_error(errs):
    for l in errs.splitlines():
        if l.startswith("error") or "uses" in l:
            return l.strip()[:200]
    return errs.strip()[:200]


def evaluate(run_dir, crate, task):
    t0 = now()
    p = subprocess.run([str(task.eval), str(run_dir / crate)], capture_output=True, text=True,
                       env={**os.environ, "EVAL_TARGET": os.environ.get("EVAL_TARGET", "x86")})
    (run_dir / "eval.log").write_text(p.stdout + p.stderr)
    m = re.search(r"tests: (\d+) of (\d+) passed", p.stdout)
    return {"eval_exit": p.returncode, "eval_passed": f"{m.group(1)}/{m.group(2)}" if m else None,
            "eval_result": (re.findall(r"RESULT (.*)", p.stdout) or [None])[-1],
            "eval_fails": re.findall(r"FAILED check (.*)", p.stdout),
            "eval_last": (re.findall(r"the last check printed: (.*)", p.stdout) or [None])[-1],
            "eval_s": round(now() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--model", choices=["qwen", "oss"], default="qwen")
    ap.add_argument("--task", default=str(HERE / "tasks/kvmap"))
    ap.add_argument("--n", type=int, default=1, help="samples per function at draft time (1: greedy)")
    ap.add_argument("--temp", type=float, default=0.7)
    ap.add_argument("--repair", choices=["chain", "tree"], default="chain")
    ap.add_argument("--k", type=int, default=4, help="tree: children per parent")
    ap.add_argument("--parents", type=int, default=2, help="tree: parents per function (distinct errors)")
    ap.add_argument("--repair-temp", type=float, default=0.7)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--select", choices=["first", "majority", "tests"], default="first")
    ap.add_argument("--tests", type=int, default=4, help="test cases per test branch")
    ap.add_argument("--test-branches", type=int, default=2)
    ap.add_argument("--test-temp", type=float, default=0.6)
    ap.add_argument("--constrain", action="store_true")
    ap.add_argument("--target", choices=["arm64", "x86"], default="arm64")
    ap.add_argument("--measure-x86", action="store_true")
    ap.add_argument("--max-tokens", type=int, default=0)
    ap.add_argument("--budget", type=float, default=5.0)
    ap.add_argument("--no-eval", action="store_true")
    ap.add_argument("--runs-dir", default="", help="where runs/RUN goes (default arms/D2/runs)")
    ap.add_argument("--checker", choices=["checksh", "arm64"], default="checksh",
                    help="per-branch check: check.sh FAST=1 (x86 stage 1) or the native arm64 object step")
    ap.add_argument("--ycomb", action="store_true", help="section 10's rules: cycle detection + decreasing measure")
    ap.add_argument("--brounds", type=int, default=2, help="ycomb + tests: behaviour repair rounds")
    a = ap.parse_args()
    if spent() > a.budget - 0.3:
        sys.exit(f"ledger at ${spent():.2f}: too close to the ${a.budget} budget")
    run = Run(a.run, a)
    (run.dir / "args.json").write_text(json.dumps(vars(a), indent=1))
    t_start = now()
    run.coder.flush.remote()
    run.phase("flush cache", t_start)
    t0 = now()
    run.generate("prefix", [{"kind": "prefix", "cont": "", "params": {"max_new_tokens": 1, "temperature": 0.0}}])
    run.phase("prefill prefix", t0)
    chosen, cands = run.run()
    full_ok = run.finish(chosen)
    gpu_wall = now() - t_start
    ledger(a.run, "run (flush to merged check)", gpu_wall)
    unfilled = [n for n in run.task.names if n not in chosen]
    ph = run.phases
    summary = {
        "run": a.run, "args": vars(a), "phases": ph, "wall_s_total": round(gpu_wall, 2),
        "wall_s_gen": round(sum(d for n, d in ph if n.startswith("gen")), 2),
        "wall_s_checks": round(sum(d for n, d in ph if n.startswith("check")), 2),
        "wall_s_select": round(sum(d for n, d in ph if n.startswith(("select", "tests"))), 2),
        "wall_s_full_check": round(sum(d for n, d in ph if n.startswith("full check")), 2),
        "gens": [{k: v for k, v in g.items()} for g in run.gens],
        "prompt_tokens": sum(g["prompt_tokens"] for g in run.gens),
        "cached_tokens": sum(g["cached_tokens"] for g in run.gens),
        "prefilled_tokens": sum(g["prefilled_tokens"] for g in run.gens),
        "decode_tokens": sum(g["decode_tokens"] for g in run.gens),
        "branches": dict(run.branch_counts), "widest_batch": max(g["branches"] for g in run.gens),
        "check_runs": len(run.checks), "check_cache_hits": run.cache_hits,
        "check_failures": sum(1 for c in run.checks if not c["ok"]),
        "check_failures_by_kind": dict(collections.Counter(c["kind"] for c in run.checks if not c["ok"])),
        "check_s_mean": round(sum(c["s"] for c in run.checks) / max(1, len(run.checks)), 3),
        "check_cpu_s": round(sum(c["s"] for c in run.checks), 2),
        "rounds_used": run.rounds_used,
        "ystats": dict(run.ystats), "ytraces": {c["name"] + "#" + str(c["id"]): c["trace"]
                                                for c in getattr(run, "chains", {}).values()},
        "bstats": getattr(run, "bstats", None),
        "chosen": {n: {"round": c["round"], "sample": c["sample"], "votes": c.get("votes"), "tag": c.get("tag")}
                   for n, c in chosen.items()},
        "votes": run.votes, "unfilled": unfilled, "full_check_ok": full_ok,
        "tests": getattr(run, "tests_info", None), "select_info": getattr(run, "select_info", None),
        "modal_dollars_run": round(gpu_wall * RATE, 4),
    }
    if not a.no_eval:
        summary.update(evaluate(run.dir, run.task.crate, run.task))
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: summary[k] for k in summary if k not in ("gens", "phases", "args", "chosen")}, indent=1,
                     default=str))


if __name__ == "__main__":
    main()
