import io
import os
import re
import time
import uuid
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Dict, Any, Tuple
from urllib.parse import urlparse
import requests
from pypdf import PdfReader
from rich.console import Console

from src.config import DATA_DIR, PDF_CHUNK_SIZE, PDF_CHUNK_OVERLAP

console = Console()

# Hard security caps for untrusted in-memory uploads (prevents zip-bombs & RAM OOM)
MAX_DECOMPRESSED_XML_BYTES = 25 * 1024 * 1024  # 25 MB max XML inside a .docx
MAX_EXTRACTED_CHARS = 3_000_000  # ~3M chars (~750k tokens max per file)


def sanitize_filename(name: str) -> str:
    """Strip directory traversal and unsafe HTML/shell characters from filename."""
    base = Path(name or "document").name
    cleaned = re.sub(r"[^a-zA-Z0-9_\.\- ]", "_", base).strip()
    return cleaned[:140] or f"doc_{uuid.uuid4().hex[:8]}"


def is_valid_url(url: str) -> bool:
    """Check if the given string is a valid HTTP/HTTPS URL."""
    try:
        result = urlparse(url)
        return all([result.scheme in ("http", "https"), result.netloc])
    except Exception:
        return False


def download_pdf_from_url(url: str) -> Path:
    """Downloads a PDF file from a web URL and saves it into the data/ directory."""
    console.print(f"[cyan]Downloading PDF from URL:[/cyan] {url}")
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    }
    response = requests.get(url, headers=headers, stream=True, timeout=30)
    response.raise_for_status()

    parsed = urlparse(url)
    filename = os.path.basename(parsed.path)
    if not filename.endswith(".pdf"):
        filename = f"doc_{uuid.uuid4().hex[:8]}.pdf"

    filename = re.sub(r"[^a-zA-Z0-9_\.-]", "_", filename)
    target_path = DATA_DIR / filename

    with open(target_path, "wb") as f:
        for chunk in response.iter_content(chunk_size=8192):
            if chunk:
                f.write(chunk)

    console.print(f"[green]Successfully saved to:[/green] {target_path}")
    return target_path


def chunk_text(
    text: str,
    chunk_size: int = PDF_CHUNK_SIZE,
    chunk_overlap: int = PDF_CHUNK_OVERLAP
) -> List[str]:
    """
    Structure-aware text chunker:
    Prefers natural paragraph, newline, or sentence boundaries inside the window
    so equations and clauses are preserved cleanly while maintaining target overlap.
    """
    if not text:
        return []

    text = re.sub(r"\r\n?", "\n", text).strip()
    text_length = len(text)
    if text_length <= chunk_size:
        return [text] if text else []

    chunks: List[str] = []
    start = 0
    min_break = int(chunk_size * 0.55)

    while start < text_length:
        raw_end = min(start + chunk_size, text_length)
        end = raw_end

        if raw_end < text_length:
            window = text[start:raw_end]
            cut = -1
            for sep in ("\n\n", "\n", ". ", "; ", ", ", " "):
                pos = window.rfind(sep, min_break)
                if pos != -1:
                    cut = pos + len(sep)
                    break
            if cut > 0:
                end = start + cut

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= text_length:
            break

        next_start = max(start + 1, end - chunk_overlap)
        start = next_start

    return chunks


def _extract_pdf_pages_fast(
    file_path: Path | None = None,
    file_bytes: bytes | None = None,
    max_chars: int | None = MAX_EXTRACTED_CHARS
) -> Tuple[int, List[Tuple[int, str]], str]:
    """
    Extract (page_num, page_text) pairs from PDF file or in-memory bytes.
    Uses PyMuPDF (fitz) when available (5-15x faster), falling back cleanly to pypdf.
    Returns (total_pages, [(page_num, text), ...], engine_name).
    """
    pages_out: List[Tuple[int, str]] = []

    try:
        import pymupdf
    except ImportError:
        pymupdf = None

    if pymupdf is not None:
        try:
            doc = pymupdf.open(stream=file_bytes, filetype="pdf") if file_bytes is not None else pymupdf.open(str(file_path))
            try:
                total_pages = len(doc)
                total_chars = 0
                for idx in range(total_pages):
                    txt = (doc[idx].get_text("text") or "").strip()
                    if txt:
                        total_chars += len(txt)
                        if max_chars is not None and total_chars > max_chars:
                            raise ValueError("Extracted text exceeds safe maximum limit.")
                        pages_out.append((idx + 1, txt))
                return total_pages, pages_out, "pymupdf"
            finally:
                doc.close()
        except ValueError:
            raise
        except Exception as e:
            console.print(f"[yellow]PyMuPDF fallback to pypdf ({e})[/yellow]")
            pages_out = []

    reader = PdfReader(io.BytesIO(file_bytes)) if file_bytes is not None else PdfReader(str(file_path))
    total_pages = len(reader.pages)
    total_chars = 0
    for idx, page in enumerate(reader.pages):
        txt = (page.extract_text() or "").strip()
        if txt:
            total_chars += len(txt)
            if max_chars is not None and total_chars > max_chars:
                raise ValueError("Extracted text exceeds safe maximum limit.")
            pages_out.append((idx + 1, txt))
    return total_pages, pages_out, "pypdf"


def _extract_docx_bytes(file_bytes: bytes) -> List[Tuple[int, str]]:
    """
    Zero-dependency .docx text extractor using stdlib zipfile + XML with zip-bomb caps.
    """
    if not file_bytes.startswith(b"PK"):
        raise ValueError("Invalid .docx signature (not a valid OOXML archive).")

    with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Invalid .docx file: missing word/document.xml.")
        info = zf.getinfo("word/document.xml")
        if info.file_size > MAX_DECOMPRESSED_XML_BYTES:
            raise ValueError("DOCX content exceeds safe decompressed size limit.")
        xml_bytes = zf.read("word/document.xml")

    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs: List[str] = []
    for para in root.findall(".//w:p", ns):
        texts = [node.text for node in para.findall(".//w:t", ns) if node.text]
        joined = "".join(texts).strip()
        if joined:
            paragraphs.append(joined)

    full_text = "\n\n".join(paragraphs)[:MAX_EXTRACTED_CHARS]
    if not full_text.strip():
        return []
    return [(1, full_text)]


def extract_and_chunk_bytes(
    file_bytes: bytes,
    filename: str,
    source_label: str | None = None
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    In-memory extraction & chunking for uploaded files (.pdf, .docx, .txt, .md).
    Validates magic bytes/encodings strictly without touching disk.
    """
    t0 = time.perf_counter()
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    src = source_label or safe_name

    if ext == ".pdf":
        if b"%PDF" not in file_bytes[:1024]:
            raise ValueError(f"'{safe_name}' does not have a valid %PDF file header.")
        total_pages, page_pairs, engine = _extract_pdf_pages_fast(file_bytes=file_bytes)
    elif ext == ".docx":
        page_pairs = _extract_docx_bytes(file_bytes)
        total_pages = 1
        engine = "docx-xml"
    elif ext in (".txt", ".md"):
        if b"\x00" in file_bytes[:4096]:
            raise ValueError(f"'{safe_name}' appears to be binary rather than UTF-8 text.")
        decoded = file_bytes.decode("utf-8", errors="replace").strip()[:MAX_EXTRACTED_CHARS]
        page_pairs = [(1, decoded)] if decoded else []
        total_pages = 1
        engine = "text"
    else:
        raise ValueError(f"Unsupported file type '{ext}'. Allowed: .pdf, .docx, .txt, .md")

    all_chunks: List[Dict[str, Any]] = []
    chunk_counter = 0
    total_chars = sum(len(txt) for _, txt in page_pairs)

    for page_num, page_text in page_pairs:
        for chunk in chunk_text(page_text):
            chunk_counter += 1
            all_chunks.append({
                "id": str(uuid.uuid4()),
                "text": chunk,
                "metadata": {
                    "source": src,
                    "filename": safe_name,
                    "page": page_num,
                    "chunk_index": chunk_counter
                }
            })

    stats = {
        "filename": safe_name,
        "engine": engine,
        "size_mb": round(len(file_bytes) / (1024 * 1024), 3),
        "total_pages": total_pages,
        "non_empty_pages": len(page_pairs),
        "empty_pages": max(0, total_pages - len(page_pairs)),
        "extracted_chars": total_chars,
        "chunk_count": len(all_chunks),
        "parse_sec": round(time.perf_counter() - t0, 3),
    }
    return all_chunks, stats


def extract_and_chunk_pdf_with_stats(source: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Extracts and chunks a local PDF or URL and returns both chunks and exact timing/page telemetry.
    """
    t0 = time.perf_counter()
    if is_valid_url(source):
        file_path = download_pdf_from_url(source)
        source_identifier = source
    else:
        file_path = Path(source)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {source}")
        source_identifier = file_path.name

    console.print(f"[cyan]Extracting text from:[/cyan] {file_path.name}")
    total_pages, page_pairs, engine = _extract_pdf_pages_fast(file_path=file_path, max_chars=None)
    console.print(f"[dim]Engine: {engine} | Pages: {len(page_pairs)}/{total_pages} text-bearing[/dim]")

    all_chunks: List[Dict[str, Any]] = []
    chunk_counter = 0
    extracted_chars = 0

    for page_num, page_text in page_pairs:
        extracted_chars += len(page_text)
        for chunk in chunk_text(page_text):
            chunk_counter += 1
            all_chunks.append({
                "id": str(uuid.uuid4()),
                "text": chunk,
                "metadata": {
                    "source": source_identifier,
                    "filename": file_path.name,
                    "page": page_num,
                    "chunk_index": chunk_counter
                }
            })

    parse_sec = round(time.perf_counter() - t0, 3)
    console.print(
        f"[green]Extracted {len(all_chunks)} chunks from {len(page_pairs)}/{total_pages} pages "
        f"in {parse_sec:.2f}s ({engine}).[/green]"
    )
    stats = {
        "filename": file_path.name,
        "engine": engine,
        "size_mb": round(file_path.stat().st_size / (1024 * 1024), 2),
        "total_pages": total_pages,
        "non_empty_pages": len(page_pairs),
        "empty_pages": max(0, total_pages - len(page_pairs)),
        "extracted_chars": extracted_chars,
        "chunk_count": len(all_chunks),
        "parse_sec": parse_sec,
    }
    return all_chunks, stats


def extract_and_chunk_pdf(source: str) -> List[Dict[str, Any]]:
    """Backward-compatible wrapper returning extracted chunks only."""
    chunks, _ = extract_and_chunk_pdf_with_stats(source)
    return chunks
