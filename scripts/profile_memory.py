import json
import os
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROBES = {
    "baseline_unoptimized": {
        "env": {
            "ENABLE_CROSS_ENCODER": "true",
        },
        "unset_threads": True,
        "threads": "None",
        "lazy_load": "False",
        "cross_encoder": "True",
        "run_trim": "False",
    },
    "hardened_single_thread": {
        "env": {
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "ORT_THREAD_POOL_SIZE": "1",
            "MALLOC_TRIM_THRESHOLD_": "100000",
            "ENABLE_CROSS_ENCODER": "false",
        },
        "unset_threads": False,
        "threads": "1",
        "lazy_load": "True",
        "cross_encoder": "False",
        "run_trim": "True",
    },
}


CHILD_SNIPPET = """
import json, os, sys, time, psutil
sys.path.insert(0, '.')
proc = psutil.Process(os.getpid())
def rss(): return round(proc.memory_info().rss / (1024 * 1024), 2)

rss_boot = rss()
from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from src.vector_store import trim_memory

t0 = time.perf_counter()
emb = TextEmbedding(model_name="BAAI/bge-small-en-v1.5", threads={threads}, lazy_load={lazy_load})
rerank = TextCrossEncoder(model_name="Xenova/ms-marco-MiniLM-L-6-v2", threads={threads} or 1, lazy_load={lazy_load}) if {cross_encoder} else None
rss_init = rss()

vec = list(emb.embed(["Explain scaled dot-product attention variance."]))[0].tolist()
if rerank:
    list(rerank.rerank("attention", ["Attention scales dot product by sqrt(d_k)."]))
rss_after_infer = rss()

if {run_trim}:
    trim_memory()
rss_final = rss()

print(json.dumps({{
    "rss_boot_mb": rss_boot,
    "rss_after_init_mb": rss_init,
    "rss_peak_infer_mb": rss_after_infer,
    "rss_after_trim_mb": rss_final,
    "elapsed_sec": round(time.perf_counter() - t0, 2)
}}))
"""


def run_memory_profile() -> dict:
    results = {}
    for name, cfg in PROBES.items():
        env = os.environ.copy()
        if cfg["unset_threads"]:
            for k in (
                "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS", "ORT_THREAD_POOL_SIZE"
            ):
                env.pop(k, None)
        env.update(cfg["env"])

        code = CHILD_SNIPPET.format(
            threads=cfg["threads"],
            lazy_load=cfg["lazy_load"],
            cross_encoder=cfg["cross_encoder"],
            run_trim=cfg["run_trim"],
        )
        completed = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(BASE_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        last_line = [ln for ln in completed.stdout.strip().splitlines() if ln.strip().startswith("{")][-1]
        results[name] = json.loads(last_line)

    base_peak = results["baseline_unoptimized"]["rss_peak_infer_mb"]
    hard_final = results["hardened_single_thread"]["rss_after_trim_mb"]
    reduction_pct = round(((base_peak - hard_final) / max(base_peak, 1.0)) * 100.0, 1)
    summary = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "platform": sys.platform,
        "cpu_count": os.cpu_count(),
        "baseline": results["baseline_unoptimized"],
        "hardened": results["hardened_single_thread"],
        "reduction_pct": reduction_pct,
    }
    out_file = BASE_DIR / "MEMORY_PROFILE.json"
    out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    data = run_memory_profile()
    print(json.dumps(data, indent=2))
