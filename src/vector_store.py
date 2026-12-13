import os
import time
import gc
from typing import List, Dict, Any, Optional, Tuple
import logfire
from rich.console import Console
from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from qdrant_client import QdrantClient
from qdrant_client.http import models

from src.config import (
    QDRANT_URL,
    QDRANT_API_KEY,
    QDRANT_COLLECTION,
    STORAGE_DIR,
    TOP_K_CHUNKS,
    ENABLE_CROSS_ENCODER,
    EMBEDDING_MODEL
)

console = Console()


def trim_memory():
    """Force Python GC and ask Linux glibc to release heap pages back to OS."""
    gc.collect()
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def get_rss_mb() -> float:
    """Return current process resident set size (VmRSS) in megabytes."""
    try:
        import psutil
        return round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 2)
    except Exception:
        pass
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024.0, 2)
    except Exception:
        pass
    return 0.0


class VectorStore:
    def __init__(
        self,
        collection_name: str = QDRANT_COLLECTION,
        qdrant_url: Optional[str] = None,
        qdrant_api_key: Optional[str] = None,
        threads: Optional[int] = 1,
        prefer_grpc: bool = False,
        enable_cross_encoder: Optional[bool] = None,
        providers: Optional[List[str]] = None
    ):
        self.collection_name = collection_name
        self.qdrant_url = (qdrant_url if qdrant_url is not None else QDRANT_URL).strip()
        self.qdrant_api_key = (qdrant_api_key if qdrant_api_key is not None else QDRANT_API_KEY).strip()
        self.threads = threads
        self.prefer_grpc = prefer_grpc
        self.providers = providers
        self.storage_mode = "uninitialized"
        self.last_error = ""

        # Lazy-loaded 384D BGE bi-encoder (threads=1 keeps Render container <180MB RAM)
        embed_kwargs: Dict[str, Any] = {
            "model_name": EMBEDDING_MODEL or "BAAI/bge-small-en-v1.5",
            "threads": threads,
            "lazy_load": True,
        }
        if providers:
            embed_kwargs["providers"] = providers
        self.embedding_model = TextEmbedding(**embed_kwargs)
        self.enable_reranker = ENABLE_CROSS_ENCODER if enable_cross_encoder is None else enable_cross_encoder
        self.reranker = None
        if self.enable_reranker:
            try:
                self.reranker = TextCrossEncoder(
                    model_name="Xenova/ms-marco-MiniLM-L-6-v2",
                    threads=threads if threads else 1,
                    lazy_load=True
                )
                console.print(f"[dim]Cross-Encoder Re-Ranker initialized ({threads or 'auto'} thread(s)).[/dim]")
            except Exception as e:
                console.print(f"[yellow]Could not initialize Cross-Encoder: {e}. Using vector search scores.[/yellow]")
                self.reranker = None

        self.vector_size = 384
        self.client = self._init_client()
        self._ensure_collection(self.client, self.collection_name)

    def _init_client(self) -> QdrantClient:
        """
        1. Connects to Qdrant Cloud (if API key or HTTPS URL is configured)
        2. Checks local Docker Qdrant (http://localhost:6333)
        3. Falls back cleanly to embedded local disk storage in ./qdrant_storage
        """
        is_cloud = bool(
            self.qdrant_api_key
            or "qdrant.tech" in self.qdrant_url
            or "cloud.qdrant.io" in self.qdrant_url
            or self.qdrant_url.startswith("https://")
        )
        if is_cloud:
            try:
                client = QdrantClient(
                    url=self.qdrant_url,
                    api_key=self.qdrant_api_key or None,
                    timeout=60.0,
                    prefer_grpc=self.prefer_grpc,
                    check_compatibility=False
                )
                client.get_collections()
                self.storage_mode = "cloud_grpc" if self.prefer_grpc else "cloud"
                console.print(f"[bold green]Connected to Qdrant Cloud ({self.storage_mode}) at[/bold green] {self.qdrant_url}")
                return client
            except Exception as e:
                # If gRPC port was blocked, retry over HTTPS REST before falling back
                if self.prefer_grpc:
                    try:
                        client = QdrantClient(
                            url=self.qdrant_url,
                            api_key=self.qdrant_api_key or None,
                            timeout=60.0,
                            prefer_grpc=False,
                            check_compatibility=False
                        )
                        client.get_collections()
                        self.storage_mode = "cloud"
                        console.print(f"[bold green]Connected to Qdrant Cloud (REST fallback) at[/bold green] {self.qdrant_url}")
                        return client
                    except Exception as e2:
                        e = e2
                self.last_error = str(e)
                console.print(f"[yellow]Could not connect to Qdrant Cloud: {e}. Falling back to local storage.[/yellow]")

        try:
            client = QdrantClient(url=self.qdrant_url, timeout=1.5, check_compatibility=False)
            client.get_collections()
            self.storage_mode = "local_server"
            console.print(f"[green]Connected to local Qdrant server at[/green] {self.qdrant_url}")
            return client
        except Exception as e:
            if not self.last_error:
                self.last_error = str(e)
            self.storage_mode = "local_fallback"
            console.print(f"[yellow]Qdrant server not reachable at {self.qdrant_url}. Using embedded local storage at {STORAGE_DIR}[/yellow]")
            return QdrantClient(path=str(STORAGE_DIR))

    def _ensure_collection(self, client: QdrantClient, collection_name: str, ensure_session_indexes: bool = False):
        """Ensure collection exists with cosine distance and required payload indexes."""
        collections = [c.name for c in client.get_collections().collections]
        if collection_name not in collections:
            console.print(f"[cyan]Creating collection:[/cyan] '{collection_name}' (vector size {self.vector_size})")
            client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=self.vector_size,
                    distance=models.Distance.COSINE
                )
            )

        # Ensure fast O(1) payload filtering indexes exist (skip harmlessly in embedded mode if unneeded)
        if getattr(client, "_client", None) is not None and not hasattr(getattr(client, "_client", None), "location"):
            pass
        try:
            info = client.get_collection(collection_name)
            existing_indexes = set((info.payload_schema or {}).keys())
            if "filename" not in existing_indexes:
                client.create_payload_index(
                    collection_name=collection_name,
                    field_name="filename",
                    field_schema=models.PayloadSchemaType.KEYWORD
                )
            if ensure_session_indexes or collection_name != QDRANT_COLLECTION:
                if "session_id" not in existing_indexes:
                    client.create_payload_index(
                        collection_name=collection_name,
                        field_name="session_id",
                        field_schema=models.PayloadSchemaType.KEYWORD
                    )
                if "expires_at" not in existing_indexes:
                    client.create_payload_index(
                        collection_name=collection_name,
                        field_name="expires_at",
                        field_schema=models.PayloadSchemaType.INTEGER
                    )
        except Exception:
            pass

    def has_file(self, filename: str, collection_name: Optional[str] = None) -> bool:
        """Check whether chunks for a given filename already exist in Qdrant (for fast checkpointing)."""
        target_col = collection_name or self.collection_name
        try:
            res = self.client.count(
                collection_name=target_col,
                count_filter=models.Filter(
                    must=[models.FieldCondition(key="filename", match=models.MatchValue(value=filename))]
                ),
                exact=False
            )
            return int(getattr(res, "count", 0) or 0) > 0
        except Exception:
            return False

    def get_collection_stats(self, collection_name: Optional[str] = None) -> Dict[str, Any]:
        """Return live collection metrics (point count, status, storage mode)."""
        target_col = collection_name or self.collection_name
        try:
            info = self.client.get_collection(target_col)
            return {
                "collection": target_col,
                "storage_mode": self.storage_mode,
                "points_count": getattr(info, "points_count", 0) or 0,
                "indexed_vectors_count": getattr(info, "indexed_vectors_count", 0) or 0,
                "status": str(getattr(info, "status", "unknown"))
            }
        except Exception as e:
            return {
                "collection": target_col,
                "storage_mode": self.storage_mode,
                "points_count": 0,
                "error": str(e)
            }

    def add_chunks_with_stats(
        self,
        chunks: List[Dict[str, Any]],
        embed_batch_size: int = 32,
        upsert_batch_size: int = 150,
        extra_payload: Optional[Dict[str, Any]] = None,
        client_override: Optional[QdrantClient] = None,
        collection_override: Optional[str] = None,
        quiet: bool = False
    ) -> Tuple[int, Dict[str, float]]:
        """
        Streams embeddings in memory-safe mini-batches and upserts to Qdrant with retry logic.
        Returns (uploaded_count, {"embed_sec": ..., "upsert_sec": ..., "total_sec": ...}).
        """
        if not chunks:
            return 0, {"embed_sec": 0.0, "upsert_sec": 0.0, "total_sec": 0.0}

        t_start = time.perf_counter()
        embed_sec = 0.0
        upsert_sec = 0.0
        client = client_override or self.client
        target_col = collection_override or self.collection_name
        total_uploaded = 0
        pending_points: List[models.PointStruct] = []

        if not quiet:
            console.print(f"[cyan]Embedding & uploading {len(chunks)} chunks in micro-batches...[/cyan]")

        def _flush_batch(batch_pts: List[models.PointStruct]) -> Tuple[int, float]:
            t_up_local = time.perf_counter()
            uploaded_local = 0
            for j in range(0, len(batch_pts), upsert_batch_size):
                up_batch = batch_pts[j:j + upsert_batch_size]
                for attempt in range(3):
                    try:
                        client.upsert(collection_name=target_col, points=up_batch)
                        uploaded_local += len(up_batch)
                        break
                    except Exception as e:
                        if attempt == 2:
                            console.print(f"[red]Failed batch after 3 attempts: {e}[/red]")
                            raise e
                        time.sleep(1.5 * (attempt + 1))
            return uploaded_local, time.perf_counter() - t_up_local

        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as up_pool:
            inflight_future = None
            for i in range(0, len(chunks), embed_batch_size):
                batch_chunks = chunks[i:i + embed_batch_size]
                texts = [c["text"] for c in batch_chunks]

                t_emb = time.perf_counter()
                embeddings = list(self.embedding_model.embed(texts, batch_size=min(embed_batch_size, 32)))
                embed_sec += time.perf_counter() - t_emb

                for chunk, vector in zip(batch_chunks, embeddings):
                    payload = {
                        "text": chunk["text"],
                        "source": chunk["metadata"].get("source", "unknown"),
                        "filename": chunk["metadata"].get("filename", "unknown"),
                        "page": chunk["metadata"].get("page", 1),
                        "chunk_index": chunk["metadata"].get("chunk_index", 0),
                    }
                    if extra_payload:
                        payload.update(extra_payload)

                    pending_points.append(
                        models.PointStruct(
                            id=chunk["id"],
                            vector=vector.tolist(),
                            payload=payload
                        )
                    )

                is_last = (i + embed_batch_size) >= len(chunks)
                if len(pending_points) >= upsert_batch_size or (is_last and pending_points):
                    if inflight_future is not None:
                        up_cnt, up_dt = inflight_future.result()
                        total_uploaded += up_cnt
                        upsert_sec += up_dt
                    batch_copy = list(pending_points)
                    pending_points.clear()
                    inflight_future = up_pool.submit(_flush_batch, batch_copy)

                    if self.threads == 1:
                        trim_memory()

            if inflight_future is not None:
                up_cnt, up_dt = inflight_future.result()
                total_uploaded += up_cnt
                upsert_sec += up_dt

        total_sec = time.perf_counter() - t_start
        if not quiet:
            console.print(
                f"[bold green]Saved {total_uploaded} chunks into '{target_col}' "
                f"(embed {embed_sec:.2f}s | upsert {upsert_sec:.2f}s | total {total_sec:.2f}s)[/bold green]"
            )
        return total_uploaded, {
            "embed_sec": round(embed_sec, 3),
            "upsert_sec": round(upsert_sec, 3),
            "total_sec": round(total_sec, 3)
        }

    def add_chunks(self, chunks: List[Dict[str, Any]]) -> int:
        """Backward-compatible wrapper returning uploaded point count."""
        count, _ = self.add_chunks_with_stats(chunks)
        return count

    @staticmethod
    def _is_toc_or_index_chunk(text: str) -> bool:
        """Detect Table-of-Contents, Back-of-Book Index, or tiny header-only stubs without prose."""
        import re
        stripped = (text or "").strip()
        if len(stripped) < 140:
            return True
        low_text = stripped.lower()
        if "table of contents" in low_text or "....... " in low_text:
            return True
        lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
        if len(lines) < 4:
            return False
        trailing_page_lines = sum(
            1 for ln in lines
            if re.search(r"(\.{2,}\s*\d+|\s\d{1,4}(?:[–-]\d{1,4})?(?:,\s*\d{1,4}(?:[–-]\d{1,4})?)*)\s*$", ln)
        )
        short_lines = sum(1 for ln in lines if len(ln.split()) <= 5)
        low_head = lines[0].lower()
        if ("contents" in low_head or low_head == "index") and trailing_page_lines >= 2:
            return True
        if trailing_page_lines / len(lines) >= 0.35:
            return True
        if short_lines / len(lines) >= 0.70 and len(lines) >= 8:
            return True
        return False

    def _run_qdrant_query(
        self,
        client: QdrantClient,
        collection_name: str,
        query_embedding: List[float],
        limit: int,
        q_filter: Optional[models.Filter] = None
    ) -> Tuple[List[Any], float, float]:
        """
        Executes Qdrant search and returns (points, server_hnsw_ms, total_rtt_ms).
        Uses HTTP search_api when available to read Qdrant's native server-side engine execution time.
        """
        t_net = time.perf_counter()
        server_hnsw_ms = -1.0
        points: List[Any] = []

        # Attempt REST API query first to extract Qdrant's native `time` (seconds inside Rust HNSW engine)
        http_api = getattr(getattr(client, "_client", None), "http", None) or getattr(client, "http", None)
        if http_api is not None and hasattr(http_api, "search_api") and not self.prefer_grpc:
            try:
                req = models.QueryRequest(
                    query=query_embedding,
                    limit=limit,
                    with_payload=True,
                    filter=q_filter
                )
                resp = http_api.search_api.query_points(collection_name=collection_name, query_request=req)
                rtt_ms = (time.perf_counter() - t_net) * 1000.0
                if getattr(resp, "time", None) is not None:
                    server_hnsw_ms = round(float(resp.time) * 1000.0, 2)
                points = list(resp.result.points) if getattr(resp, "result", None) else []
                if server_hnsw_ms < 0:
                    server_hnsw_ms = round(rtt_ms, 2)
                return points, server_hnsw_ms, round(rtt_ms, 2)
            except Exception:
                pass

        try:
            resp = client.query_points(
                collection_name=collection_name,
                query=query_embedding,
                query_filter=q_filter,
                limit=limit,
                with_payload=True
            )
        except Exception:
            # Recover cleanly if idle HTTP/TLS keep-alive socket was closed after inactivity
            if client is self.client:
                self.client = self._init_client()
                client = self.client
                resp = client.query_points(
                    collection_name=collection_name,
                    query=query_embedding,
                    query_filter=q_filter,
                    limit=limit,
                    with_payload=True
                )
            else:
                raise
        rtt_ms = round((time.perf_counter() - t_net) * 1000.0, 2)
        points = list(resp.points)
        # Embedded Qdrant runs in-process so RTT == HNSW engine time
        return points, rtt_ms, rtt_ms

    def search_with_metrics(
        self,
        query: str,
        top_k: int = TOP_K_CHUNKS,
        candidate_pool: int = 6,
        session_id: Optional[str] = None,
        client_override: Optional[QdrantClient] = None,
        collection_override: Optional[str] = None
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Retrieves top_k semantic chunks plus exact latency telemetry:
        embed_ms, qdrant_hnsw_ms, network_rtt_ms, rerank_ms, and total_retrieval_ms.
        """
        t_all = time.perf_counter()
        client = client_override or self.client
        target_col = collection_override or self.collection_name

        q_filter = None
        if session_id:
            q_filter = models.Filter(
                must=[
                    models.FieldCondition(key="session_id", match=models.MatchValue(value=session_id))
                ],
                must_not=[
                    models.FieldCondition(key="is_manifest", match=models.MatchValue(value=True))
                ]
            )

        with logfire.span("vector_retrieval_and_rerank", query_len=len(query), target_top_k=top_k):
            t_emb = time.perf_counter()
            query_embedding = list(self.embedding_model.embed([query]))[0].tolist()
            embed_ms = round((time.perf_counter() - t_emb) * 1000.0, 2)

            limit = max(top_k * 3, candidate_pool, 12)
            search_results, qdrant_hnsw_ms, network_rtt_ms = self._run_qdrant_query(
                client=client,
                collection_name=target_col,
                query_embedding=query_embedding,
                limit=limit,
                q_filter=q_filter
            )

            candidates: List[Dict[str, Any]] = []
            for hit in search_results:
                payload = getattr(hit, "payload", {}) or {}
                txt = payload.get("text", "")
                candidates.append({
                    "score": round(float(hit.score), 4),
                    "vector_score": round(float(hit.score), 4),
                    "text": txt,
                    "source": payload.get("source", "unknown"),
                    "filename": payload.get("filename", "unknown"),
                    "page": payload.get("page", 1),
                    "chunk_index": payload.get("chunk_index", 0),
                    "_is_toc": self._is_toc_or_index_chunk(txt),
                })

            # Demote Table of Contents / Back-of-Book Index chunks when substantive prose exists
            prose_candidates = [c for c in candidates if not c["_is_toc"]]
            if len(prose_candidates) >= top_k:
                candidates = prose_candidates
            else:
                candidates.sort(key=lambda c: (c["_is_toc"], -c["score"]))
            for c in candidates:
                c.pop("_is_toc", None)

            rerank_ms = 0.0
            if self.reranker and candidates:
                t_rr = time.perf_counter()
                try:
                    candidate_texts = [c["text"] for c in candidates]
                    with logfire.span("cross_encoder_scoring", candidate_count=len(candidate_texts)):
                        rerank_scores = list(self.reranker.rerank(query, candidate_texts))
                    for c, r_score in zip(candidates, rerank_scores):
                        c["score"] = round(float(r_score), 4)
                    candidates.sort(key=lambda x: x["score"], reverse=True)
                    candidates = candidates[:top_k]
                    rerank_ms = round((time.perf_counter() - t_rr) * 1000.0, 2)
                except Exception as e:
                    console.print(f"[yellow]Re-ranking fallback to vector score: {e}[/yellow]")
                    candidates = candidates[:top_k]
            else:
                candidates = candidates[:top_k]

            if self.threads == 1:
                trim_memory()

            metrics = {
                "embed_ms": embed_ms,
                "qdrant_hnsw_ms": qdrant_hnsw_ms,
                "network_rtt_ms": network_rtt_ms,
                "rerank_ms": rerank_ms,
                "total_retrieval_ms": round((time.perf_counter() - t_all) * 1000.0, 2),
                "hits": len(candidates),
                "top_cosine": candidates[0]["vector_score"] if candidates else 0.0
            }
            return candidates, metrics

    def search(self, query: str, top_k: int = TOP_K_CHUNKS, candidate_pool: int = 6) -> List[Dict[str, Any]]:
        """Backward-compatible wrapper returning retrieved chunk list."""
        results, _ = self.search_with_metrics(query=query, top_k=top_k, candidate_pool=candidate_pool)
        return results

    def close(self):
        """Explicitly closes client to release file locks cleanly."""
        try:
            self.client.close()
        except Exception:
            pass
