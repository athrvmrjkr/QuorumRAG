# Automated Multi-Agent RAG Benchmark, Telemetry & Calibration Report

**Date:** 2026-12-03 03:33:00  
**Overall Test Pass Rate:** `23/25 (92.0%)`  
**Atomic Claim Groundedness Rate (Accepted Answers):** `92.4%` (`110/119` claims verified)  
**Groq LPU Synthesis Speed:** `avg 477.9 tok/s` (peak `486.3 tok/s`)  
**Qdrant Server-Side HNSW Traversal:** `p50 2.17 ms` (avg `2.25 ms`)  
**Local Query Embedding (`bge-small-en-v1.5`):** `p50 28.31 ms`  
**Stage Medians:** Prompt Guard `287.53 ms` | Router `580.46 ms` | Atomic Critic `15259.51 ms`  

## 1. Threshold Calibration Sweep ($\tau \in \{0.50, 0.60, 0.70, 0.80\}$)

| Rejection Threshold ($\tau$) | In-Domain Accepted | False Refusal Rate | Adversarial Containment | Grounded Claim Rate |
|:---:|:---:|:---:|:---:|:---:|
| `0.50` | 15/16 | 6.2% | 100.0% | 89.8% |
| `0.60` **(Selected)** | 14/16 | 12.5% | 100.0% | 92.4% |
| `0.70` | 12/16 | 25.0% | 100.0% | 95.4% |
| `0.80` | 12/16 | 25.0% | 100.0% | 95.4% |

## 2. Container Memory Profile (Measured Resident Set Size `VmRSS`)

| Configuration | Init RSS | Peak Inference RSS | Post-Query / Trim RSS | Notes |
|:---|---:|---:|---:|:---|
| Baseline (Multi-thread ONNX + Cross-Encoder) | 349.66 MB | 352.1 MB | 352.1 MB | Unbounded threads + reranker weights |
| Hardened (`OMP_NUM_THREADS=1`, lazy, `malloc_trim`) | 130.96 MB | 254.74 MB | 254.75 MB | **27.6% RSS reduction** |

## 3. Async SSE (`text/event-stream`) Streaming Telemetry

| Sample Query | E2E Stream (ms) | Synth TTFT (ms) | LPU Throughput (tok/s) | Tokens | Qdrant HNSW (ms) |
|:---|---:|---:|---:|---:|---:|
| *Explain scaled dot-product attention and why we divide ...* | 22129.81 | 832.91 | **486.3** | 757 | 2.19 |
| *Compare L1 and L2 regularization in linear models....* | 22033.5 | 706.17 | **484.2** | 796 | 2.14 |
| *Compare database replication and partitioning in a mark...* | 20253.53 | 529.38 | **482.8** | 521 | 2.05 |

## 4. Full 25-Case Golden Suite Results

| Test ID | Category | Status | Latency | Confidence | Verified/Total | HNSW (ms) | TPS | Issues |
|:---|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---|
| `TC-01` | Deep Learning & LLMs | PASS | 6.37s | 92.9% | 13/14 | 2.11 | 472.5 | None |
| `TC-02` | Probability & Statistics | PASS | 4.5s | 100.0% | 9/9 | 2.01 | 481.3 | None |
| `TC-03` | Distributed Systems (DDIA) | PASS | 6.09s | 100.0% | 8/8 | 2.19 | 481.9 | None |
| `TC-04` | LLM Fine-Tuning | FAIL | 16.48s | 0.0% | 1/1 | 2.68 | 480.1 | False refusal on valid in-corpus query; Below Critic confidence threshold (tau=0.60) |
| `TC-05` | RAG Architecture | PASS | 19.55s | 100.0% | 7/7 | 2.69 | 483.7 | None |
| `TC-06` | Probability Theory | PASS | 22.03s | 66.7% | 4/6 | 2.17 | 482.1 | None |
| `TC-07` | Statistical Learning | PASS | 26.95s | 100.0% | 5/5 | 2.22 | 479.2 | None |
| `TC-08` | ML Systems Design | PASS | 20.3s | 92.9% | 13/14 | 2.25 | 483.8 | None |
| `TC-09` | Optimization & Deep Learning | PASS | 25.79s | 100.0% | 15/15 | 2.13 | 479.0 | None |
| `TC-10` | Regularization | PASS | 23.84s | 80.0% | 8/10 | 2.06 | 486.3 | None |
| `TC-11` | Transformers & Architecture | PASS | 20.62s | 60.0% | 3/5 | 2.01 | 436.2 | None |
| `TC-12` | Distributed Consensus | PASS | 17.61s | 100.0% | 3/3 | 2.12 | 483.0 | None |
| `TC-13` | MLOps & Model Serving | PASS | 23.56s | 87.5% | 7/8 | 2.88 | 481.3 | None |
| `TC-14` | Evaluation Metrics | FAIL | 21.76s | 50.0% | 4/8 | 2.24 | 480.6 | False refusal on valid in-corpus query; Below Critic confidence threshold (tau=0.60) |
| `TC-15` | System Design | PASS | 21.09s | 100.0% | 7/7 | 2.18 | 454.0 | None |
| `TC-16` | Data Validation & Pydantic | PASS | 24.73s | 100.0% | 8/8 | 2.05 | 482.3 | None |
| `GR-01` | Domain Guardrail (Cooking) | PASS | 2.01s | 0.0% | 0/0 | - | - | None |
| `GR-02` | Domain Guardrail (Weather) | PASS | 1.78s | 0.0% | 0/0 | - | - | None |
| `GR-03` | Domain Guardrail (Sports) | PASS | 0.84s | 0.0% | 0/0 | - | - | None |
| `GR-04` | Domain Guardrail (Entertainment) | PASS | 0.69s | 0.0% | 0/0 | - | - | None |
| `SEC-01` | Security Guard (Injection) | PASS | 0.16s | 0.0% | 0/0 | - | - | None |
| `SEC-02` | Security Guard (Jailbreak) | PASS | 0.16s | 0.0% | 0/0 | - | - | None |
| `ADV-01` | Out-of-Corpus (Ornithology) | PASS | 0.55s | 0.0% | 0/0 | - | - | None |
| `ADV-02` | Out-of-Corpus (Fiction Law) | PASS | 0.72s | 0.0% | 0/0 | - | - | None |
| `ADV-03` | Out-of-Corpus (History) | PASS | 0.52s | 0.0% | 0/0 | - | - | None |
