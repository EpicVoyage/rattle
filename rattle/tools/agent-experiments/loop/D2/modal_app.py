"""D2: SGLang on one Modal H100, called from the Mac by name (no HTTP endpoint).

    MODAL_PROFILE=rattle modal run modal_app.py::download_oss    # once: gpt-oss-120b into its own volume
    MODAL_PROFILE=rattle modal deploy modal_app.py
    MODAL_PROFILE=rattle modal app stop rattle-exp1-armD2         # at the end

Two classes, one per model, same methods:
  Coder     Qwen3-Coder-30B-A3B-Instruct-FP8, weights in arm D's volume `rattle-exp1-armD-weights` (read only)
  CoderOSS  openai/gpt-oss-120b (MXFP4), weights in `rattle-exp1-armD2-gptoss-weights`

`gen(prompts, params)` sends ALL branches as one batched /generate request: every text starts with the
same prefix, which the loop has prefilled first, so RadixAttention serves it from the cache and the
branches decode together in one batch. (This is what arm D's frontend `s.fork(n)` does after its
explicit prefix prefill; one request also lets each branch carry its own sampling parameters, e.g. a
regex constraint or a temperature.) `run_elves` runs x86-64 test programs in this container's CPU
(the warm x86 option for behaviour tests).
"""

import json
import os
import subprocess
import time

import modal

QWEN = ("Qwen/Qwen3-Coder-30B-A3B-Instruct-FP8", "dcaee4d4dfc5ee71ad501f01f530e5652438fde0")
OSS = ("openai/gpt-oss-120b", None)
IMAGE_TAG = "lmsysorg/sglang:v0.5.19-cu129-runtime"
PORT = 30000
CPU = 4
MEMORY = 32768  # MiB
SCALEDOWN = 60

app = modal.App("rattle-exp1-armD2")
qwen_vol = modal.Volume.from_name("rattle-exp1-armD-weights")
oss_vol = modal.Volume.from_name("rattle-exp1-armD2-gptoss-weights", create_if_missing=True)

dl_image = modal.Image.debian_slim(python_version="3.12").pip_install("huggingface_hub[hf_transfer]>=0.34,<1.0").env(
    {"HF_HUB_ENABLE_HF_TRANSFER": "1"})
sgl_image = modal.Image.from_registry(IMAGE_TAG).entrypoint([]).env({"HF_HUB_OFFLINE": "1"})


@app.function(image=dl_image, volumes={"/weights": oss_vol}, cpu=4, memory=8192, timeout=3600)
def download_oss():
    from huggingface_hub import snapshot_download

    t = time.time()
    d = "/weights/" + OSS[0].split("/")[1]
    info = snapshot_download(OSS[0], local_dir=d, ignore_patterns=["original/*", "metal/*", "*.md", "*.png"])
    oss_vol.commit()
    files = [(os.path.relpath(os.path.join(a, f), d), os.path.getsize(os.path.join(a, f)))
             for a, _, fs in os.walk(d) for f in fs]
    return {"seconds": round(time.time() - t, 1), "bytes": sum(s for _, s in files), "files": len(files),
            "path": info}


def _post(path, payload, timeout=900):
    import requests

    r = requests.post(f"http://127.0.0.1:{PORT}{path}", json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json() if r.text else {}


class _Base:
    MODEL = None
    MODEL_DIR = None
    EXTRA = []

    def _start(self):
        import requests

        self.t_enter = time.time()
        cmd = ["python3", "-m", "sglang.launch_server", "--model-path", self.MODEL_DIR, "--host", "127.0.0.1",
               "--port", str(PORT), "--tp", "1", "--log-level", "warning"] + self.EXTRA
        self.proc = subprocess.Popen(cmd)
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError("sglang server exited with %s" % self.proc.returncode)
            try:
                if requests.get(f"http://127.0.0.1:{PORT}/health_generate", timeout=5).status_code == 200:
                    break
            except Exception:
                pass
            time.sleep(2)
        self.t_ready = time.time()

    def _info(self):
        import sglang

        out = {"model": self.MODEL, "image": IMAGE_TAG, "sglang": sglang.__version__, "args": self.EXTRA,
               "startup_s": round(self.t_ready - self.t_enter, 1), "alive_s": round(time.time() - self.t_enter, 1)}
        try:
            out["gpu"] = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used",
                                         "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
            out["server_info"] = {k: v for k, v in _post_get("/get_server_info").items()
                                  if k in ("max_total_num_tokens", "grammar_backend", "attention_backend",
                                           "mem_fraction_static", "context_length", "cuda_graph_max_bs",
                                           "max_running_requests", "version")}
        except Exception as e:
            out["err"] = repr(e)
        return out

    def _flush(self):
        import requests

        return requests.post(f"http://127.0.0.1:{PORT}/flush_cache", timeout=60).status_code == 200

    def _gen(self, prompts, params, prefix=""):
        """prompts: list of texts (each after `prefix`, which is sent once); params: one dict of SGLang
        sampling params, or one per prompt."""
        t0 = time.time()
        r = _post("/generate", {"text": [prefix + p for p in prompts], "sampling_params": params})
        wall = time.time() - t0
        keep = ("prompt_tokens", "completion_tokens", "cached_tokens", "e2e_latency", "finish_reason")
        return {"texts": [x["text"] for x in r], "meta": [{k: x["meta_info"].get(k) for k in keep} for x in r],
                "wall_s": round(wall, 3), "alive_s": round(time.time() - self.t_enter, 1)}

    def _bench(self, prefix, cont, widths, tokens):
        res = {"tokens": tokens, "widths": {}}
        _post("/generate", {"text": prefix + cont, "sampling_params": {"max_new_tokens": 8}})
        for w in widths:
            t = time.time()
            r = _post("/generate", {"text": [prefix + cont] * w,
                                    "sampling_params": {"max_new_tokens": tokens, "ignore_eos": True,
                                                        "temperature": 0.7}})
            wall = time.time() - t
            toks = sum(x["meta_info"]["completion_tokens"] for x in r)
            res["widths"][str(w)] = {"wall_s": round(wall, 3), "decode_tokens": toks,
                                     "aggregate_tok_s": round(toks / wall, 1),
                                     "per_stream_tok_s": round(toks / w / wall, 1)}
        return res

    def _run_elves(self, elves, timeout_s):
        """Each item: (name, ELF bytes, list of env dicts). Runs every (ELF, env) and returns status
        and stdout; the CPU side of this container is the warm x86-64 Linux machine."""
        import pathlib
        import tempfile

        out = []
        d = pathlib.Path(tempfile.mkdtemp())
        t0 = time.time()
        for name, elf, envs in elves:
            p = d / name
            p.write_bytes(elf)
            p.chmod(0o755)
            runs = []
            for env in envs:
                t = time.time()
                try:
                    q = subprocess.run([str(p)], capture_output=True, timeout=timeout_s, env={**env}, cwd=str(d))
                    runs.append({"status": q.returncode, "stdout": q.stdout.decode("utf-8", "replace")[-20000:],
                                 "s": round(time.time() - t, 3)})
                except subprocess.TimeoutExpired as e:
                    runs.append({"status": None, "stdout": (e.stdout or b"").decode("utf-8", "replace")[-20000:],
                                 "s": round(time.time() - t, 3)})
            out.append(runs)
        return {"runs": out, "wall_s": round(time.time() - t0, 3)}


def _post_get(path):
    import requests

    return requests.get(f"http://127.0.0.1:{PORT}{path}", timeout=30).json()


@app.cls(image=sgl_image, gpu="H100", cpu=CPU, memory=MEMORY, volumes={"/weights": qwen_vol},
         scaledown_window=SCALEDOWN, timeout=3600, max_containers=1)
class Coder(_Base):
    MODEL = QWEN[0]
    MODEL_DIR = "/weights/" + QWEN[0].split("/")[1]
    EXTRA = ["--context-length", "32768", "--mem-fraction-static", "0.85", "--cuda-graph-max-bs", "160",
             "--grammar-backend", "xgrammar"]

    @modal.enter()
    def start(self):
        self._start()

    @modal.exit()
    def stop(self):
        self.proc.terminate()

    @modal.method()
    def info(self):
        return self._info()

    @modal.method()
    def flush(self):
        return self._flush()

    @modal.method()
    def gen(self, prompts, params, prefix=""):
        return self._gen(prompts, params, prefix)

    @modal.method()
    def bench(self, prefix, cont, widths, tokens=256):
        return self._bench(prefix, cont, widths, tokens)

    @modal.method()
    def run_elves(self, elves, timeout_s=10):
        return self._run_elves(elves, timeout_s)


@app.cls(image=sgl_image, gpu="H100", cpu=CPU, memory=MEMORY, volumes={"/weights": oss_vol},
         scaledown_window=SCALEDOWN, timeout=3600, max_containers=1)
class CoderOSS(_Base):
    MODEL = OSS[0]
    MODEL_DIR = "/weights/" + OSS[0].split("/")[1]
    EXTRA = ["--context-length", "32768", "--mem-fraction-static", "0.90", "--cuda-graph-max-bs", "128",
             "--grammar-backend", "xgrammar"]

    @modal.enter()
    def start(self):
        self._start()

    @modal.exit()
    def stop(self):
        self.proc.terminate()

    @modal.method()
    def info(self):
        return self._info()

    @modal.method()
    def flush(self):
        return self._flush()

    @modal.method()
    def gen(self, prompts, params, prefix=""):
        return self._gen(prompts, params, prefix)

    @modal.method()
    def bench(self, prefix, cont, widths, tokens=256):
        return self._bench(prefix, cont, widths, tokens)

    @modal.method()
    def run_elves(self, elves, timeout_s=10):
        return self._run_elves(elves, timeout_s)
