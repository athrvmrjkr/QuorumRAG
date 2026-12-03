import os
from pathlib import Path
from dotenv import load_dotenv

# Base directory paths
BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
STORAGE_DIR = BASE_DIR / "qdrant_storage"

# Create directories if they do not exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

# Load .env
load_dotenv(dotenv_path=ENV_FILE)


def _clean_env(name: str, default: str = "") -> str:
    """Return stripped env value, treating YOUR_* placeholders as empty."""
    val = os.getenv(name, default).strip()
    if val.startswith("YOUR_") or "YOUR_CLUSTER" in val:
        return ""
    return val


# Primary & Per-Role Groq Configuration (100% Free Tier Models)
GROQ_API_KEY = _clean_env("GROQ_API_KEY", "")
GROQ_MODEL = _clean_env("GROQ_MODEL", "openai/gpt-oss-120b") or "openai/gpt-oss-120b"

GROQ_MODEL_BIG = _clean_env("GROQ_MODEL_BIG", GROQ_MODEL) or GROQ_MODEL
GROQ_API_KEY_BIG = _clean_env("GROQ_API_KEY_BIG", "") or GROQ_API_KEY

GROQ_MODEL_SMALL = _clean_env("GROQ_MODEL_SMALL", "openai/gpt-oss-20b") or "openai/gpt-oss-20b"
GROQ_API_KEY_SMALL = _clean_env("GROQ_API_KEY_SMALL", "") or GROQ_API_KEY

GROQ_MODEL_GUARD = _clean_env("GROQ_MODEL_GUARD", "meta-llama/llama-prompt-guard-2-86m") or "meta-llama/llama-prompt-guard-2-86m"
GROQ_API_KEY_GUARD = _clean_env("GROQ_API_KEY_GUARD", "") or GROQ_API_KEY

# Observability with Pydantic Logfire
LOGFIRE_TOKEN = _clean_env("LOGFIRE_TOKEN", "")

# Ollama local fallback
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").strip()
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:latest").strip()

# Cluster 1: Main Qdrant Vector Database (Local or Cloud)
QDRANT_URL = _clean_env("QDRANT_URL", "http://localhost:6333") or "http://localhost:6333"
QDRANT_API_KEY = _clean_env("QDRANT_API_KEY", "")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "agentic_rag").strip()

# Cluster 2: Guest Sandbox Qdrant Vector Database (Falls back cleanly to Cluster 1)
USER_QDRANT_URL = _clean_env("USER_QDRANT_URL", "") or QDRANT_URL
USER_QDRANT_API_KEY = _clean_env("USER_QDRANT_API_KEY", "") or QDRANT_API_KEY
USER_QDRANT_COLLECTION = os.getenv("USER_QDRANT_COLLECTION", "quorum_user_sessions").strip()

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5").strip()

PDF_CHUNK_SIZE = int(os.getenv("PDF_CHUNK_SIZE", "1000"))
PDF_CHUNK_OVERLAP = int(os.getenv("PDF_CHUNK_OVERLAP", "150"))

TOP_K_CHUNKS = int(os.getenv("TOP_K_CHUNKS", "6"))
CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.60"))
ENABLE_CROSS_ENCODER = os.getenv("ENABLE_CROSS_ENCODER", "false").lower() == "true"

# Guest Sandbox Defaults (Phase 2 /try)
SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", "86400"))
MAX_UPLOAD_FILES = int(os.getenv("MAX_UPLOAD_FILES", "5"))
MAX_UPLOAD_TOTAL_MB = int(os.getenv("MAX_UPLOAD_TOTAL_MB", "10"))

