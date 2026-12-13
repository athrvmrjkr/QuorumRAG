<div align="center">

# 🌌 Quorum AI
### Production Multi-Agent RAG Assistant with Real-Time Anti-Hallucination Verification

[![Live Demo](https://img.shields.io/badge/Demo-Live%20on%20Render-46E3B7?style=for-the-badge&logo=render&logoColor=white)](https://quorum-r6n0.onrender.com)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Qdrant](https://img.shields.io/badge/Qdrant-Cloud%20Cluster-DC2626?style=for-the-badge&logo=qdrant&logoColor=white)](https://qdrant.tech)
[![Groq LPU](https://img.shields.io/badge/Groq-LPU%20Inference-F05A28?style=for-the-badge&logo=groq&logoColor=white)](https://groq.com)
[![Logfire](https://img.shields.io/badge/Pydantic-Logfire%20Tracing-E92063?style=for-the-badge&logo=pydantic&logoColor=white)](https://logfire.pydantic.dev)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://docker.com)

<p align="center">
  <b>A self-auditing Multi-Agent RAG research assistant combining Llama Prompt Guard, Groq LPU inference (478 tok/s avg), 384D Qdrant HNSW search (2.17ms p50), and Ragas-style atomic claim entailment over 27 ML &amp; statistics textbooks.</b>
</p>

[Explore Live Demo](https://quorum-r6n0.onrender.com) • [Architecture Guide](#-system-architecture) • [Key Capabilities](#-key-capabilities) • [Local Quickstart](#-quickstart)

</div>

---

## 🌟 Overview

Standard Retrieval-Augmented Generation (RAG) pipelines suffer from three fundamental flaws:
1. **Silent Hallucinations:** When retrieved documents contain insufficient evidence, traditional models fabricate convincing but mathematically false claims.
2. **Token Latency:** Multi-agent auditing usually takes 10–20 seconds per turn, degrading user experience.
3. **Mathematical Corruption:** Markdown parsers frequently destroy LaTeX expressions (e.g. converting `_i` into `<em>i</em>`), breaking mathematical equations and algorithms.

**Quorum AI** solves these challenges using a specialized **4-stage multi-agent orchestration architecture** powered by ultra-low-latency Groq LPUs, cloud-native vector search via Qdrant Cloud, and an anti-hallucination critic agent that cross-examines every synthesized claim before finalizing confidence scores.

---

## 🏗️ System Architecture

```
                       ┌────────────────────────────────────────┐
                       │     User Browser Client (100dvh)       │
                       │   Spline 3D Scene + MathJax 3 Engine   │
                       └──────────────────┬─────────────────────┘
                                          │ POST /api/chat/stream (or /api/chat/sse)
                                          ▼
                      ┌──────────────────────────────────────────┐
                      │         FastAPI Async ASGI Engine        │
                      │  - Async NDJSON & text/event-stream SSE  │
                      │  - Pydantic Logfire OTel Tracing         │
                      │  - Kernel malloc_trim(0) & /health probe │
                      └──────────────────┬───────────────────────┘
                                         │
                                         ▼
                      ┌──────────────────────────────────────────┐
                      │ Stage 0: Prompt Injection Guard          │
                      │ meta-llama/llama-prompt-guard-2-86m      │
                      └──────────────────┬───────────────────────┘
                                         │ (Safe Prompt)
        ┌────────────────────────────────┼────────────────────────────────┐
        │ Stage 1: Domain Intent Router  │ Stage 2: Dense Cloud Retrieval │
        │                                │                                │
        │ openai/gpt-oss-20b (JSON)      │ bge-small-en-v1.5 (384-dim)    │
        │        │                       │        │                       │
        │        ▼                       │        ▼                       │
        │ Domain Guardrail Check         │ Qdrant Cloud HNSW (37,699 vec) │
        │ (Blocks off-topic early)       │ + TOC/Index Stub Filter (top-6)│
        └────────────────┬───────────────┴────────────────┬───────────────┘
                         │                                │
                         └────────────────┬───────────────┘
                                          ▼
                        ┌──────────────────────────────────┐
                        │ Stage 3: Synthesizer Agent       │
                        │ - openai/gpt-oss-120b (Groq LPU) │
                        │ - Grounded Context Injection     │
                        │ - LaTeX Math & Comparison Tables │
                        └─────────────────┬────────────────┘
                                          │
                                          ▼
                        ┌──────────────────────────────────┐
                        │ Stage 4: Semantic Entailment     │
                        │          Critic Agent            │
                        │ - openai/gpt-oss-20b Auditor     │
                        │ - Verified / Total Claim Ratio   │
                        │ - Gate Replacement if < tau=0.60 │
                        └─────────────────┬────────────────┘
                                          │
                                          ▼
                       ┌─────────────────────────────────────┐
                       │ Final Verified Stream Payload:      │
                       │ Tokens + Confidence % + Page Citations│
                       └─────────────────────────────────────┘
```

---

## ⚡ Key Capabilities

- **Real-Time Async Streaming Verification:** True `async def` NDJSON (`/api/chat/stream`) & SSE (`/api/chat/sse`) streaming at **477.9 tok/s avg (`486.3` peak)** with live atomic claim entailment auditing.
- **Semantic Atomic Claim Entailment Critic:** Decomposes answers into factual claims, checks semantic entailment against retrieved `<DOCUMENT_CHUNK>` payloads, and halts outputs below the calibrated rejection threshold ($\tau = 0.60$).
- **Two-Layer Input Guardrails:** Screens prompt injections via `llama-prompt-guard-2-86m` (`287.5 ms` p50) and off-topic chatter via `gpt-oss-20b` (`580.5 ms` p50), blocking unrelated noise before vector search.
- **TOC/Index Stub Filtering & Socket Recovery:** Filters out noisy Table-of-Contents, Back-of-Book Index, and tiny `<140`-char header stubs over a `3x` Qdrant candidate pool while auto-recovering idle cloud sockets.
- **Sub-180MB Live Server Memory (`161.65 MB` idle RSS):** Enforces single-thread execution (`OMP_NUM_THREADS=1`, `ORT_THREAD_POOL_SIZE=1`), lazy ONNX initialization, and Linux `glibc` `malloc_trim(0)` heap compaction for 512MB cloud tiers.
- **Glassmorphic Ruixen UI:** Custom dual-ring orbital brand emblem, dynamic viewport ergonomics (`100dvh`), and full mobile horizontal touch actions.

---

## 🛠️ Technology Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Big LLM (Synthesizer)** | **Groq LPU** (`openai/gpt-oss-120b`) | Grounded academic synthesis, LaTeX math & comparison tables |
| **Small LLM (Router & Critic)** | **Groq LPU** (`openai/gpt-oss-20b`) | Intent routing & Ragas-style atomic claim entailment ($\tau = 0.60$) |
| **Security Guardrail** | **Groq LPU** (`meta-llama/llama-prompt-guard-2-86m`) | Sub-300ms prompt injection & jailbreak screening |
| **Vector Database** | **Qdrant Cloud** (`37,699` vectors indexed) | `2.17ms` p50 server-side HNSW cosine traversal |
| **Embedding & PDF Parser** | **FastEmbed** (`BAAI/bge-small-en-v1.5`) + **PyMuPDF** | `384`-dim dense embeddings + paragraph-aware extraction |
| **Backend Framework** | **FastAPI** + **Uvicorn** (ASGI) | True `async def` NDJSON & SSE (`text/event-stream`) streaming |
| **Observability** | **Pydantic Logfire** | OpenTelemetry-native live spans, latency metrics & traces |
| **Frontend UI** | **Vanilla HTML5/CSS3/ES6** + **Spline 3D** | High-performance, zero-framework glassmorphism interface |
| **Math Engine** | **MathJax 3** + **Fira Code** | Full LaTeX formula rendering and syntax formatting |
| **Deployment** | **Docker** (Python 3.11-slim) on **Render** | Hardened non-root container (`OMP_NUM_THREADS=1`, `malloc_trim`) |

---

## 📊 Verified Evaluation, Calibration & Memory Benchmarks

Quorum AI is continuously benchmarked via [`src/evaluate.py`](./src/evaluate.py) across a **25-query Golden Suite** (16 in-corpus technical queries across 27 textbooks, 4 domain guardrail traps, 2 prompt-injection attacks, and 3 out-of-corpus adversarial traps):

| Metric | Measured Result | Source |
| :--- | :---: | :--- |
| **25-Query Suite Pass Rate** | **`23/25 (92.0%)`** | [`EVALUATION_REPORT.md`](./EVALUATION_REPORT.md) |
| **Atomic Claim Groundedness** | **`92.4%` (`110/119` claims)** | Critic entailment across accepted answers |
| **Prompt Injection & Guardrail Accuracy** | **`100.0%` (`6/6`)** | `287.5 ms` Guard / `580.5 ms` Router medians |
| **Adversarial Hallucination Containment** | **`100.0%` (`3/3`)** | Rejected or gated below $\tau = 0.60$ |
| **Groq LPU Synthesis Speed** | **`477.9 tok/s` avg (`486.3` peak)** | Async SSE TTFT: `529 – 833 ms` |
| **Qdrant Server-Side HNSW Search** | **`2.17 ms` p50 (`2.25 ms` avg)** | Over `37,699` 384D vectors (`bge-small` `28.3 ms` embed) |

### Threshold Calibration Sweep ($\tau \in \{0.50, 0.60, 0.70, 0.80\}$)

| Threshold ($\tau$) | In-Domain Accepted | False Refusal Rate | Adversarial Containment | Grounded Claim Rate |
| :---: | :---: | :---: | :---: | :---: |
| `0.50` | 15/16 | 6.2% | 100.0% | 89.8% |
| **`0.60` (Selected)** | **14/16** | **12.5%** | **100.0%** | **92.4%** |
| `0.70` | 12/16 | 25.0% | 100.0% | 95.4% |
| `0.80` | 12/16 | 25.0% | 100.0% | 95.4% |

📄 Full per-query logs, SSE streaming telemetry, and container RSS benchmarks: [`EVALUATION_REPORT.md`](./EVALUATION_REPORT.md) | [`INGESTION_REPORT.md`](./INGESTION_REPORT.md)

---

## 🚀 Quickstart

### Prerequisites
- Python 3.10+
- Free Groq API Key ([console.groq.com](https://console.groq.com/keys))
- Free Qdrant Cloud Cluster or local Qdrant instance

### 1. Clone Repository
```bash
git clone https://github.com/athrvmrjkr/QuorumRAG.git
cd QuorumRAG
```

### 2. Set Up Virtual Environment
```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

pip install -r requirements.txt
```

### 3. Configure Environment Variables
Create a `.env` file in the root directory:
```env
# Groq Inference Keys & Tiered Models (Free Tier)
GROQ_API_KEY=gsk_your_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-120b
GROQ_MODEL_BIG=openai/gpt-oss-120b
GROQ_MODEL_SMALL=openai/gpt-oss-20b
GROQ_MODEL_GUARD=meta-llama/llama-prompt-guard-2-86m

# Qdrant Cloud or Local Vector Database
QDRANT_URL=https://your-cluster-url.cloud.qdrant.io:6333
QDRANT_API_KEY=your_qdrant_api_key_here
QDRANT_COLLECTION=agentic_rag

# Embeddings & Retrieval Parameters
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
TOP_K_CHUNKS=6
CONFIDENCE_THRESHOLD=0.60
ENABLE_CROSS_ENCODER=false

# Optional Logfire Observability Token
LOGFIRE_TOKEN=
```

### 4. Ingest Documents (Optional)
Place your reference technical PDFs in the `data/` directory and run:
```bash
python -m src.main --ingest-dir data
```

### 5. Launch Application
```bash
uvicorn src.app:app --host 0.0.0.0 --port 8000 --reload
```
Open **`http://localhost:8000`** in your browser.

---

## 🐳 Docker Deployment

Build and run using the optimized, low-memory production container:

```bash
docker build -t quorum-rag .
docker run -p 8000:7860 --env-file .env quorum-rag
```

---

## 🔒 Security & Privacy

- **Read-Only Public Endpoints:** Web client interfaces only query vector endpoints; ingestion and admin operations are isolated.
- **Stateless Cloud Execution:** User questions and chat turns are streamed ephemeral in-memory; no proprietary queries are persisted to local disk.
- **Non-Root Execution:** Docker container runs under UID `1000` (`appuser`) with stripped write privileges.

---

## 👨‍💻 Author

**Atharva Mirajkar**  
- **GitHub:** [@athrvmrjkr](https://github.com/athrvmrjkr)  
- **Live Assistant:** [quorum-r6n0.onrender.com](https://quorum-r6n0.onrender.com)  

---

## 📄 License
This project is open-source under the [MIT License](LICENSE).

