"""Arm D: one open code model behind SGLang on one Modal H100, called from the Mac with no HTTP endpoint.

    MODAL_PROFILE=rattle modal run modal_app.py::download      # once: weights into the volume (CPU only)
    MODAL_PROFILE=rattle modal deploy modal_app.py              # then loop.py calls Coder by name
    MODAL_PROFILE=rattle modal app stop rattle-exp1-armD        # at the end

`Coder.branches(prefix, conts, ...)` is an SGLang frontend program: `s += prefix`, `s.fork(len(conts))`,
then each fork appends its own continuation and generates. The fork commits the prefix once (one
prefill, into RadixAttention's cache), and the branches' requests run concurrently in one decode
batch, each finding the prefix in the cache. It returns the texts and SGLang's own counts per branch
(prompt_tokens, cached_tokens, completion_tokens) and wall times measured in the container.
"""

import json
import os
import subprocess
import time

import modal

MODEL = "Qwen/Qwen3-Coder-30B-A3B-Instruct-FP8"
REVISION = "dcaee4d4dfc5ee71ad501f01f530e5652438fde0"
MODEL_DIR = "/weights/" + MODEL.split("/")[1]
IMAGE_TAG = "lmsysorg/sglang:v0.5.19-cu129-runtime"
PORT = 30000
GPU = "H100"
CPU = 4
MEMORY = 32768  # MiB

app = modal.App("rattle-exp1-armD")
weights = modal.Volume.from_name("rattle-exp1-armD-weights", create_if_missing=True)

dl_image = modal.Image.debian_slim(python_version="3.12").pip_install("huggingface_hub[hf_transfer]>=0.34,<1.0").env(
    {"HF_HUB_ENABLE_HF_TRANSFER": "1"})
sgl_image = modal.Image.from_registry(IMAGE_TAG).entrypoint([]).env({"HF_HUB_OFFLINE": "1"})


@app.function(image=dl_image, volumes={"/weights": weights}, cpu=4, memory=8192, timeout=3600)
def download():
    from huggingface_hub import snapshot_download

    t = time.time()
    snapshot_download(MODEL, revision=REVISION, local_dir=MODEL_DIR,
                      allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.py", "*.jinja"])
    weights.commit()
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(MODEL_DIR) for f in fs)
    return {"seconds": round(time.time() - t, 1), "bytes": size}


def _post(path, payload, timeout=600):
    import requests

    r = requests.post(f"http://127.0.0.1:{PORT}{path}", json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json() if r.text else {}


@app.cls(image=sgl_image, gpu=GPU, cpu=CPU, memory=MEMORY, volumes={"/weights": weights},
         scaledown_window=120, timeout=3600, max_containers=1)
class Coder:
    @modal.enter()
    def start(self):
        import requests

        self.t_enter = time.time()
        cmd = ["python3", "-m", "sglang.launch_server", "--model-path", MODEL_DIR, "--host", "127.0.0.1",
               "--port", str(PORT), "--tp", "1", "--context-length", "32768", "--mem-fraction-static", "0.85",
               "--cuda-graph-max-bs", "64", "--log-level", "warning"]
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
        import sglang as sgl

        sgl.set_default_backend(sgl.RuntimeEndpoint(f"http://127.0.0.1:{PORT}"))

    @modal.exit()
    def stop(self):
        self.proc.terminate()

    @modal.method()
    def info(self) -> dict:
        import sglang

        out = {"model": MODEL, "image": IMAGE_TAG, "sglang": sglang.__version__,
               "startup_s": round(self.t_ready - self.t_enter, 1), "alive_s": round(time.time() - self.t_enter, 1)}
        try:
            out["gpu"] = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                                        capture_output=True, text=True).stdout.strip()
        except Exception as e:
            out["gpu"] = repr(e)
        return out

    @modal.method()
    def flush(self) -> bool:
        import requests

        return requests.post(f"http://127.0.0.1:{PORT}/flush_cache", timeout=60).status_code == 200

    @modal.method()
    def branches(self, prefix: str, conts: list, max_tokens: int = 1500, temperature: float = 0.0,
                 top_p: float = 1.0, top_k: int = -1) -> dict:
        """The SGLang frontend fork: prefix once, len(conts) branches decoded in one batch."""
        import sglang as sgl

        marks = {}
        outs = [None] * len(conts)
        metas = [None] * len(conts)

        @sgl.function
        def program(s, prefix, conts):
            s += prefix
            marks["t_forking"] = time.time()
            forks = s.fork(len(conts))  # commits the prefix: one prefill, max_new_tokens=0
            marks["t_forked"] = time.time()
            for f, c in zip(forks, conts):
                f += c
                f += sgl.gen("out", max_tokens=max_tokens, temperature=temperature, top_p=top_p, top_k=top_k)
            for i, f in enumerate(forks):
                outs[i] = f["out"]
                metas[i] = f.get_meta_info("out")
                marks.setdefault("t_first_done", time.time())
            marks["t_done"] = time.time()

        t0 = time.time()
        state = program.run(prefix=prefix, conts=conts)
        state.sync()
        t1 = time.time()
        keep = ("prompt_tokens", "completion_tokens", "cached_tokens", "e2e_latency", "finish_reason")
        return {
            "texts": outs,
            "meta": [{k: m.get(k) for k in keep if m and k in m} for m in metas],
            "meta_keys": sorted(metas[0].keys()) if metas and metas[0] else [],
            "wall_s": round(t1 - t0, 3),
            "prefix_commit_s": round(marks["t_forked"] - marks["t_forking"], 3),
            "branches_s": round(marks["t_done"] - marks["t_forked"], 3),
            "alive_s": round(time.time() - self.t_enter, 1),
        }

    @modal.method()
    def bench(self, prefix: str, cont: str, widths: list, tokens: int = 256) -> dict:
        """Decode speed: `width` copies of prefix+cont at once, each exactly `tokens` new tokens
        (ignore_eos), through /generate as one batch. Plus time to first token by streaming, cold
        (cache flushed) and warm (prefix cached)."""
        import requests

        res = {"tokens": tokens, "widths": {}}
        _post("/generate", {"text": prefix + cont, "sampling_params": {"max_new_tokens": 8}})  # warm up
        for w in widths:
            t = time.time()
            r = _post("/generate", {"text": [prefix + cont] * w,
                                    "sampling_params": {"max_new_tokens": tokens, "ignore_eos": True,
                                                        "temperature": 0.7}})
            wall = time.time() - t
            toks = sum(x["meta_info"]["completion_tokens"] for x in r)
            res["widths"][str(w)] = {"wall_s": round(wall, 3), "decode_tokens": toks,
                                     "aggregate_tok_s": round(toks / wall, 1),
                                     "per_stream_tok_s": round(toks / w / wall, 1),
                                     "cached_tokens_first": r[0]["meta_info"].get("cached_tokens")}

        def ttft():
            t = time.time()
            with requests.post(f"http://127.0.0.1:{PORT}/generate", stream=True, timeout=600,
                               json={"text": prefix + cont, "stream": True,
                                     "sampling_params": {"max_new_tokens": 16}}) as r:
                first = None
                last = None
                for line in r.iter_lines():
                    if line and line.startswith(b"data:") and b"[DONE]" not in line:
                        if first is None:
                            first = time.time() - t
                        last = json.loads(line[5:])
                return round(first, 3), (last or {}).get("meta_info", {})

        requests.post(f"http://127.0.0.1:{PORT}/flush_cache", timeout=60)
        res["ttft_cold_s"], m = ttft()
        res["ttft_cold_meta"] = {k: m.get(k) for k in ("prompt_tokens", "cached_tokens")}
        res["ttft_warm_s"], m = ttft()
        res["ttft_warm_meta"] = {k: m.get(k) for k in ("prompt_tokens", "cached_tokens")}
        res["alive_s"] = round(time.time() - self.t_enter, 1)
        return res
