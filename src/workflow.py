import asyncio
import json
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, AsyncGenerator
import logfire
from rich.console import Console

from src.config import BASE_DIR, CONFIDENCE_THRESHOLD, TOP_K_CHUNKS
from src.ingestion import extract_and_chunk_pdf_with_stats
from src.vector_store import VectorStore, trim_memory, get_rss_mb
from src.agents import RAGAgents, VerificationResult

console = Console()

DOMAIN_REFUSAL_MSG = (
    "I am a specialized AI Research Assistant focused exclusively on **Machine Learning, "
    "Deep Learning, Statistics, LLMs, and System Design**.\n\n"
    "I cannot assist with queries outside these domains (*{reason}*).\n\n"
    "**I can, however, help you with:**\n"
    "- Large Language Model architectures, fine-tuning, and pre-training\n"
    "- Designing data-intensive applications and distributed system architectures\n"
    "- Mathematical statistics, probability theory, and ML derivations\n"
    "- Production MLOps pipelines and technical interview preparation"
)

WORKSPACE_REFUSAL_MSG = (
    "Your question appears outside the scope of your uploaded documents (*{reason}*).\n\n"
    "Try asking a question about the content, clauses, concepts, or summaries of the files in your workspace."
)

SECURITY_REFUSAL_MSG = (
    "I cannot process this request because it triggered our **Prompt Injection Security Guardrail**.\n\n"
    "Please ask a direct question about the reference documents."
)


def _collect_unique_sources(chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicate retrieved chunks by (source, page) while preserving best score & snippet."""
    unique_sources: List[Dict[str, Any]] = []
    seen = set()
    for c in chunks:
        key = (c.get("source"), c.get("page"))
        if key not in seen:
            seen.add(key)
            unique_sources.append({
                "source": c.get("source"),
                "filename": c.get("filename"),
                "page": c.get("page"),
                "score": round(float(c.get("score", 0.0)), 4),
                "snippet": (c.get("text", "") or "")[:450]
            })
    return unique_sources


def _format_stream_packet(payload: Dict[str, Any], sse_format: bool = False) -> str:
    body = json.dumps(payload)
    return f"data: {body}\n\n" if sse_format else f"{body}\n"


class RAGWorkflow:
    def __init__(self):
        self.vector_store = VectorStore()
        self.agents = RAGAgents()

    def ingest_document(self, source: str) -> int:
        """Ingests a PDF from either a web URL or a local file path."""
        with logfire.span("ingest_document", source=source):
            console.rule("[bold cyan]Step 1: Ingesting Knowledge Base Document[/bold cyan]")
            chunks, _ = extract_and_chunk_pdf_with_stats(source)
            if not chunks:
                console.print("[red]No text could be extracted from the document.[/red]")
                return 0

            console.rule("[bold cyan]Step 2: Storing Vectors & Metadata in Qdrant[/bold cyan]")
            count = self.vector_store.add_chunks(chunks)
            logfire.info("Document ingested successfully", source=source, total_chunks=count)
            return count

    def ingest_directory(
        self,
        dir_path: str,
        resume: bool = True,
        report_path: Optional[Path] = None,
        fast_cli: bool = True
    ) -> int:
        """
        Scans a directory for .pdf files and ingests them sequentially into Qdrant.
        Captures exact per-file extraction, embedding, and upsert timing telemetry
        and writes a full Markdown INGESTION_REPORT.md.
        """
        with logfire.span("ingest_directory", directory=dir_path):
            p = Path(dir_path)
            if not p.exists() or not p.is_dir():
                raise FileNotFoundError(f"Directory not found: {dir_path}")

            pdf_files = sorted(p.glob("*.pdf"), key=lambda f: f.stat().st_size)
            if not pdf_files:
                console.print(f"[yellow]No PDF files found in {dir_path}[/yellow]")
                return 0

            # Use multi-core threads + gRPC during offline CLI bulk ingestion when enabled
            ingest_store = self.vector_store
            temp_store: Optional[VectorStore] = None
            if fast_cli:
                try:
                    import onnxruntime as ort
                    avail_providers = ort.get_available_providers()
                    gpu_providers = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if p in avail_providers]
                    selected_providers = (gpu_providers + ["CPUExecutionProvider"]) if gpu_providers else None
                    cpu_threads = max(2, min((os_cpu_count() or 4), 8))
                    temp_store = VectorStore(
                        collection_name=self.vector_store.collection_name,
                        qdrant_url=self.vector_store.qdrant_url,
                        qdrant_api_key=self.vector_store.qdrant_api_key,
                        threads=cpu_threads,
                        prefer_grpc=True,
                        enable_cross_encoder=False,
                        providers=selected_providers
                    )
                    ingest_store = temp_store
                    accel = gpu_providers[0] if gpu_providers else f"CPU(threads={cpu_threads})"
                    console.print(f"[cyan]Fast CLI Ingest Mode active: {accel}, Qdrant={ingest_store.storage_mode}[/cyan]")
                except Exception:
                    ingest_store = self.vector_store

            console.print(f"[bold cyan]Found {len(pdf_files)} PDFs to ingest in {dir_path}[/bold cyan]")
            t_suite_start = time.perf_counter()
            total_chunks = 0
            file_reports: List[Dict[str, Any]] = []

            try:
                for i, pdf_file in enumerate(pdf_files, 1):
                    console.rule(f"[bold yellow]Document [{i}/{len(pdf_files)}]: {pdf_file.name}[/bold yellow]")
                    size_mb = round(pdf_file.stat().st_size / (1024 * 1024), 2)

                    if resume and ingest_store.has_file(pdf_file.name):
                        console.print(f"[dim]Skipping '{pdf_file.name}' (already indexed in Qdrant).[/dim]")
                        file_reports.append({
                            "filename": pdf_file.name,
                            "size_mb": size_mb,
                            "pages": "-",
                            "non_empty_pages": "-",
                            "empty_pages": "-",
                            "chunks": "-",
                            "parse_sec": 0.0,
                            "embed_sec": 0.0,
                            "upsert_sec": 0.0,
                            "total_sec": 0.0,
                            "status": "SKIPPED (already indexed)"
                        })
                        continue

                    try:
                        t_file = time.perf_counter()
                        chunks, p_stats = extract_and_chunk_pdf_with_stats(str(pdf_file))
                        if not chunks:
                            file_reports.append({
                                "filename": pdf_file.name,
                                "size_mb": size_mb,
                                "pages": p_stats["total_pages"],
                                "non_empty_pages": 0,
                                "empty_pages": p_stats["empty_pages"],
                                "chunks": 0,
                                "parse_sec": p_stats["parse_sec"],
                                "embed_sec": 0.0,
                                "upsert_sec": 0.0,
                                "total_sec": round(time.perf_counter() - t_file, 3),
                                "status": "EMPTY/SCANNED_PDF"
                            })
                            continue

                        added, u_stats = ingest_store.add_chunks_with_stats(
                            chunks,
                            embed_batch_size=64 if fast_cli else 32,
                            upsert_batch_size=250 if fast_cli else 150
                        )
                        total_chunks += added
                        status = "OK" if p_stats["empty_pages"] < p_stats["total_pages"] * 0.5 else "PARTIAL_SCANNED"
                        file_reports.append({
                            "filename": pdf_file.name,
                            "size_mb": size_mb,
                            "pages": p_stats["total_pages"],
                            "non_empty_pages": p_stats["non_empty_pages"],
                            "empty_pages": p_stats["empty_pages"],
                            "chunks": added,
                            "parse_sec": p_stats["parse_sec"],
                            "embed_sec": u_stats["embed_sec"],
                            "upsert_sec": u_stats["upsert_sec"],
                            "total_sec": round(time.perf_counter() - t_file, 3),
                            "status": status
                        })
                    except Exception as e:
                        console.print(f"[red]Error ingesting {pdf_file.name}: {e}. Skipping.[/red]")
                        file_reports.append({
                            "filename": pdf_file.name,
                            "size_mb": size_mb,
                            "pages": "-",
                            "non_empty_pages": "-",
                            "empty_pages": "-",
                            "chunks": 0,
                            "parse_sec": 0.0,
                            "embed_sec": 0.0,
                            "upsert_sec": 0.0,
                            "total_sec": 0.0,
                            "status": f"ERROR: {str(e)[:40]}"
                        })

                total_elapsed = round(time.perf_counter() - t_suite_start, 2)
                col_stats = ingest_store.get_collection_stats()
            finally:
                if temp_store is not None:
                    temp_store.close()

            target_report = report_path or (BASE_DIR / "INGESTION_REPORT.md")
            self._write_ingestion_report(target_report, file_reports, total_chunks, total_elapsed, col_stats)

            console.print(
                f"\n[bold green]Ingestion complete in {total_elapsed:.2f}s! "
                f"Uploaded {total_chunks} new chunks (collection total: {col_stats.get('points_count', 0)}).[/bold green]"
            )
            logfire.info("Directory ingestion complete", total_files=len(pdf_files), total_chunks=total_chunks, elapsed_sec=total_elapsed)
            return total_chunks

    @staticmethod
    def _write_ingestion_report(
        path: Path,
        rows: List[Dict[str, Any]],
        new_chunks: int,
        elapsed_sec: float,
        col_stats: Dict[str, Any]
    ):
        total_mb = sum(float(r["size_mb"]) for r in rows)
        sum_parse = round(sum(float(r["parse_sec"]) for r in rows), 2)
        sum_embed = round(sum(float(r["embed_sec"]) for r in rows), 2)
        sum_upsert = round(sum(float(r["upsert_sec"]) for r in rows), 2)
        throughput = round(new_chunks / max(elapsed_sec, 0.1), 1) if new_chunks else 0.0

        md = [
            "# Ingestion Timing & Corpus Telemetry Report\n",
            f"**Generated:** {time.strftime('%Y-%m-%d %H:%M:%S')}  ",
            f"**Target Collection:** `{col_stats.get('collection')}` (`{col_stats.get('storage_mode')}`)  ",
            f"**Files Scanned:** `{len(rows)}` (`{total_mb:.2f} MB`)  ",
            f"**New Chunks Uploaded:** `{new_chunks}` | **Total Qdrant Points:** `{col_stats.get('points_count', 0)}`  ",
            f"**Total Wall Time:** `{elapsed_sec:.2f}s` (`{throughput} chunks/sec`)  ",
            f"**Stage Totals:** Parse `{sum_parse}s` | Embed `{sum_embed}s` | Qdrant Upsert `{sum_upsert}s`\n",
            "## Per-File Breakdown\n",
            "| File | Size (MB) | Pages (Text/Total) | Chunks | Parse (s) | Embed (s) | Upsert (s) | Total (s) | Status |",
            "|:---|---:|---:|---:|---:|---:|---:|---:|:---|"
        ]
        for r in rows:
            pages_col = f"{r['non_empty_pages']}/{r['pages']}" if r["pages"] != "-" else "-"
            md.append(
                f"| `{r['filename'][:55]}` | {r['size_mb']:.2f} | {pages_col} | {r['chunks']} | "
                f"{r['parse_sec']:.2f} | {r['embed_sec']:.2f} | {r['upsert_sec']:.2f} | {r['total_sec']:.2f} | {r['status']} |"
            )
        path.write_text("\n".join(md) + "\n", encoding="utf-8")

    def ask(
        self,
        query: str,
        threshold: float = CONFIDENCE_THRESHOLD,
        top_k: int = TOP_K_CHUNKS
    ) -> Dict[str, Any]:
        """
        Executes the full 5-stage multi-agent pipeline synchronously with exact stage telemetry:
        0. Prompt Injection Guard (llama-prompt-guard-2-86m)
        1. Domain Intent Router (openai/gpt-oss-20b)
        2. Dense Retrieval (384D bge-small + Qdrant HNSW)
        3. Answer Synthesis (openai/gpt-oss-120b)
        4. Atomic Claim Entailment Critic (openai/gpt-oss-20b, tau = threshold)
        """
        t_start = time.perf_counter()
        with logfire.span("rag_ask_workflow", query_len=len(query), threshold=threshold):
            # 0. Security Guardrail
            guard = self.agents.check_prompt_injection(query)
            if not guard.is_safe:
                return {
                    "answer": SECURITY_REFUSAL_MSG,
                    "confidence": 0.0,
                    "is_grounded": False,
                    "reasoning": f"Blocked by Prompt Guard ({guard.injection_score:.3f}).",
                    "sources": [],
                    "telemetry": {
                        "guard_ms": guard.latency_ms,
                        "guard_model": guard.model,
                        "total_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
                        "rss_mb": get_rss_mb()
                    }
                }

            # 1. Domain Relevance Router
            relevance = self.agents.check_query_relevance(query)
            if not relevance.is_relevant:
                return {
                    "answer": DOMAIN_REFUSAL_MSG.format(reason=relevance.reason),
                    "confidence": 0.0,
                    "is_grounded": False,
                    "reasoning": f"Refused by Domain Guardrail. Topic: {relevance.topic}.",
                    "sources": [],
                    "telemetry": {
                        "guard_ms": guard.latency_ms,
                        "router_ms": relevance.latency_ms,
                        "router_model": relevance.model,
                        "total_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
                        "rss_mb": get_rss_mb()
                    }
                }

            # 2. Vector Retrieval
            retrieved_chunks, ret_metrics = self.vector_store.search_with_metrics(query, top_k=top_k)
            if not retrieved_chunks:
                return {
                    "answer": "No relevant documents found in the vector database to answer this question.",
                    "confidence": 0.0,
                    "is_grounded": False,
                    "reasoning": "Knowledge base empty or no matching chunks found.",
                    "sources": [],
                    "telemetry": {
                        "guard_ms": guard.latency_ms,
                        "router_ms": relevance.latency_ms,
                        **ret_metrics,
                        "total_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
                        "rss_mb": get_rss_mb()
                    }
                }

            # 3. Big LLM Synthesis
            draft_answer, synth_metrics = self.agents.synthesize_answer_with_metrics(query, retrieved_chunks)

            # 4. Atomic Claim Entailment Critic
            verification: VerificationResult = self.agents.verify_and_critique(
                query=query,
                context_chunks=retrieved_chunks,
                draft_answer=draft_answer,
                threshold=threshold
            )

            unique_sources = _collect_unique_sources(retrieved_chunks)
            final_answer = draft_answer if verification.confidence_score >= threshold else verification.final_verified_answer
            trim_memory()

            telemetry = {
                "guard_ms": guard.latency_ms,
                "guard_model": guard.model,
                "router_ms": relevance.latency_ms,
                "router_model": relevance.model,
                **ret_metrics,
                **synth_metrics,
                "critic_ms": verification.latency_ms,
                "critic_model": verification.model,
                "verified_claims": len(verification.verified_claims),
                "unsupported_claims": len(verification.identified_hallucinations),
                "total_claims": verification.total_claims,
                "threshold": threshold,
                "total_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
                "rss_mb": get_rss_mb()
            }

            return {
                "answer": final_answer,
                "confidence": round(verification.confidence_score * 100, 1),
                "is_grounded": verification.is_grounded,
                "verified_claims": verification.verified_claims,
                "hallucinations_detected": verification.identified_hallucinations,
                "total_claims": verification.total_claims,
                "reasoning": verification.reasoning,
                "sources": unique_sources,
                "telemetry": telemetry
            }

    async def stream_ask(
        self,
        query: str,
        sse_format: bool = False,
        session_id: Optional[str] = None,
        domain_summary: Optional[str] = None,
        allowed_topics: Optional[List[str]] = None,
        user_context: Optional[str] = None,
        style_hint: Optional[str] = None,
        client_override: Any = None,
        collection_override: Optional[str] = None,
        top_k: int = TOP_K_CHUNKS
    ) -> AsyncGenerator[str, None]:
        """
        True Non-Blocking Async Streaming Pipeline (supports both NDJSON and standard SSE `text/event-stream`).
        """
        t_start = time.perf_counter()
        try:
            logfire.info("rag_stream_workflow_start", query_len=len(query), has_session=bool(session_id))

            # 0. Security Guardrail
            yield _format_stream_packet({"type": "status", "message": "Checking request security..."}, sse_format)
            guard = await self.agents.acheck_prompt_injection(query)
            if not guard.is_safe:
                yield _format_stream_packet({"type": "refusal", "message": SECURITY_REFUSAL_MSG}, sse_format)
                return

            # 1. Intent & Domain Router
            yield _format_stream_packet({"type": "status", "message": "Checking query domain relevance..."}, sse_format)
            relevance = await self.agents.acheck_query_relevance(
                query,
                domain_summary=domain_summary,
                allowed_topics=allowed_topics
            )
            if not relevance.is_relevant:
                tpl = WORKSPACE_REFUSAL_MSG if session_id else DOMAIN_REFUSAL_MSG
                yield _format_stream_packet({"type": "refusal", "message": tpl.format(reason=relevance.reason)}, sse_format)
                return

            # 2. Vector Retrieval (executed off the event loop)
            yield _format_stream_packet({"type": "status", "message": "Searching Qdrant knowledge base..."}, sse_format)
            retrieved_chunks, ret_metrics = await asyncio.to_thread(
                self.vector_store.search_with_metrics,
                query,
                top_k=top_k,
                session_id=session_id,
                client_override=client_override,
                collection_override=collection_override
            )
            if not retrieved_chunks:
                yield _format_stream_packet({
                    "type": "empty",
                    "message": "No relevant documents found in the vector database to answer this question."
                }, sse_format)
                return

            # 3. Async Streaming Synthesis
            yield _format_stream_packet({"type": "status", "message": "Synthesizing grounded answer..."}, sse_format)
            full_draft: List[str] = []
            synth_metrics: Dict[str, Any] = {}
            async for token in self.agents.astream_synthesize_answer(
                query,
                retrieved_chunks,
                metrics_out=synth_metrics,
                user_context=user_context,
                style_hint=style_hint
            ):
                full_draft.append(token)
                yield _format_stream_packet({"type": "token", "token": token}, sse_format)

            draft_answer = "".join(full_draft)

            # 4. Atomic Claim Entailment Critic
            yield _format_stream_packet({"type": "status", "message": "Auditing claims against citations..."}, sse_format)
            verification: VerificationResult = await self.agents.averify_and_critique(
                query=query,
                context_chunks=retrieved_chunks,
                draft_answer=draft_answer,
                threshold=CONFIDENCE_THRESHOLD
            )

            if verification.confidence_score < CONFIDENCE_THRESHOLD:
                yield _format_stream_packet({
                    "type": "replace_answer",
                    "answer": verification.final_verified_answer
                }, sse_format)

            unique_sources = _collect_unique_sources(retrieved_chunks)
            telemetry = {
                "guard_ms": guard.latency_ms,
                "guard_model": guard.model,
                "router_ms": relevance.latency_ms,
                "router_model": relevance.model,
                **ret_metrics,
                **synth_metrics,
                "critic_ms": verification.latency_ms,
                "critic_model": verification.model,
                "verified_claims": verification.verified_claims,
                "unsupported_claims": verification.identified_hallucinations,
                "verified_count": len(verification.verified_claims),
                "unsupported_count": len(verification.identified_hallucinations),
                "total_claims": verification.total_claims,
                "threshold": CONFIDENCE_THRESHOLD,
                "total_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
                "rss_mb": get_rss_mb()
            }

            yield _format_stream_packet({
                "type": "verification",
                "confidence": round(verification.confidence_score * 100, 1),
                "is_grounded": verification.is_grounded,
                "reasoning": verification.reasoning,
                "sources": unique_sources,
                "telemetry": telemetry
            }, sse_format)
        except Exception as e:
            logfire.error("rag_stream_workflow_error", error=str(e))
            yield _format_stream_packet({
                "type": "empty",
                "message": f"Service temporarily busy ({str(e)}). Please try your query again."
            }, sse_format)
        finally:
            trim_memory()

    def close(self):
        self.vector_store.close()


def os_cpu_count() -> int:
    import os
    return os.cpu_count() or 4
