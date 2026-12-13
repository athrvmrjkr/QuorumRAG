import asyncio
import sys
from pathlib import Path

# Ensure root in path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
import logfire
from src.workflow import RAGWorkflow
from src.vector_store import get_rss_mb
from src.ui_template import HTML_TEMPLATE

app = FastAPI(
    title="Quorum AI — Multi-Agent RAG Assistant",
    description="Self-auditing Multi-Agent RAG with Groq LPU, Qdrant HNSW, Atomic Claim Entailment, and Async SSE",
    version="2.0.0"
)

# Instrument FastAPI with Logfire (default does not log arbitrary custom headers)
logfire.instrument_fastapi(app)

# Initialize workflow once at startup
rag_workflow = RAGWorkflow()
ARCHITECTURE_FLOW_PATH = Path(__file__).resolve().parent / "architecture_flow.html"
ARCHITECTURE_FLOW_HTML = (
    ARCHITECTURE_FLOW_PATH.read_text(encoding="utf-8")
    if ARCHITECTURE_FLOW_PATH.exists()
    else ""
)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000, description="User question")
    history: Optional[List[Dict[str, str]]] = Field(default_factory=list)


class SourceCitation(BaseModel):
    source: str
    page: Any
    score: float
    filename: Optional[str] = None
    snippet: Optional[str] = None


class ChatResponse(BaseModel):
    answer: str
    confidence: float
    is_grounded: bool
    reasoning: str
    sources: List[SourceCitation]
    telemetry: Optional[Dict[str, Any]] = None


@app.get("/", response_class=HTMLResponse)
async def serve_chat_ui():
    """Serves the Ruixen Moon Chat interface with Spline 3D background."""
    return HTMLResponse(content=HTML_TEMPLATE)


@app.get("/architecture", response_class=HTMLResponse)
async def serve_architecture_flow():
    """Serves the interactive live architecture flow visualizer."""
    if not ARCHITECTURE_FLOW_HTML:
        raise HTTPException(status_code=404, detail="Architecture visualizer not found.")
    return HTMLResponse(content=ARCHITECTURE_FLOW_HTML)


@app.get("/health")
async def health_check():
    """
    Lightweight health & keep-alive endpoint:
    Pings Qdrant Cloud (keeping free-tier cluster active) and reports container RSS memory.
    """
    qdrant_stats = await asyncio.to_thread(rag_workflow.vector_store.get_collection_stats)
    return {
        "status": "ok" if qdrant_stats.get("storage_mode", "").startswith("cloud") else "degraded",
        "rss_mb": get_rss_mb(),
        "qdrant": qdrant_stats,
        "models": {
            "big": rag_workflow.agents.role_config["big"]["model"],
            "small": rag_workflow.agents.role_config["small"]["model"],
            "guard": rag_workflow.agents.role_config["guard"]["model"],
        }
    }


@app.post("/api/chat", response_model=ChatResponse)
async def api_chat(req: ChatRequest):
    """
    Public API: Synchronous/Offloaded Multi-Agent RAG returning answer, confidence, citations, and telemetry.
    """
    try:
        result = await asyncio.to_thread(rag_workflow.ask, req.message)
        return ChatResponse(
            answer=result.get("answer", ""),
            confidence=result.get("confidence", 0.0),
            is_grounded=result.get("is_grounded", False),
            reasoning=result.get("reasoning", ""),
            sources=result.get("sources", []),
            telemetry=result.get("telemetry")
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat/stream")
async def api_chat_stream(req: ChatRequest):
    """
    Async NDJSON stream (backward-compatible with original Ruixen UI client).
    """
    try:
        return StreamingResponse(
            rag_workflow.stream_ask(req.message, sse_format=False),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat/sse")
async def api_chat_sse(req: ChatRequest):
    """
    Standard Server-Sent Events (text/event-stream) async streaming endpoint.
    """
    try:
        return StreamingResponse(
            rag_workflow.stream_ask(req.message, sse_format=True),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import os
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run("src.app:app", host="0.0.0.0", port=port, reload=True)
