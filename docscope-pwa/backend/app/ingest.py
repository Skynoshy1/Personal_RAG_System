"""Đọc PDF/DOCX/XLSX/TXT + fallback OCR Gemini + chunking + SHA-256 dedup + embedding 768 dims."""

from __future__ import annotations

import hashlib
import io
import re
import time
from typing import Any, Callable, TypeVar

from google import genai
from google.genai import types
from openpyxl import load_workbook
from pypdf import PdfReader
from pypdf.errors import LimitReachedError, PdfReadError
from supabase import Client, create_client
import docx

from .config import settings

_T = TypeVar("_T")


class QuotaExhaustedError(RuntimeError):
    """Raised when Gemini API returns a daily quota limit (RPD) with retry delay > 120s."""


def _parse_retry_delay_seconds(msg: str) -> float:
    m = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
    if m:
        return float(m.group(1))
    m = re.search(r"retryDelay[\"']?\s*[:=]\s*[\"']?(\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
    if m:
        return float(m.group(1))
    return 62.0


def retry_gemini(fn: Callable[[], _T], max_attempts: int = 5) -> _T:
    """Retry cho lỗi tạm thời: 429 > 120s raise QuotaExhaustedError; tối đa sleep 120s/lần."""
    delay = 2.0
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            is_quota = "429" in msg or "RESOURCE_EXHAUSTED" in msg
            is_transient = is_quota or "503" in msg or "UNAVAILABLE" in msg
            if not is_transient or attempt >= max_attempts:
                raise
            if is_quota:
                parsed = _parse_retry_delay_seconds(msg)
                if parsed > 120.0:
                    raise QuotaExhaustedError(
                        f"Gemini API vượt quota ngày (retry in {parsed:.0f}s)."
                    ) from exc
                wait_s = min(parsed + 2.0, 120.0)
            else:
                wait_s = min(delay, 120.0)
            print(f"[retry_gemini] Lỗi tạm thời ({'429' if is_quota else '503'}), chờ {wait_s:.0f}s (lần {attempt}/{max_attempts})...")
            time.sleep(wait_s)
            delay *= 2
    raise RuntimeError("retry_gemini exhausted")

EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 768
CHUNK_SIZE = 850
CHUNK_OVERLAP = 150

DOC_TYPE_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("hop_dong", ("hợp đồng", "hop dong", "phụ lục hợp đồng", "contract", "hđtc", "hdtk")),
    ("boq", ("boq", "dự toán", "du toan", "khối lượng", "khoi luong", "bảng giá", "bang gia")),
    ("bien_ban", ("biên bản", "bien ban", "nghiệm thu", "nghiem thu", "họp", "minutes")),
    ("ban_ve", ("bản vẽ", "ban ve", "cad", "dwg", "mặt bằng", "mat bang", "kết cấu", "drawing")),
    ("quy_chuan", ("tcvn", "qcvn", "nghị định", "nghi dinh", "thông tư", "thong tu", "tiêu chuẩn", "quy chuẩn", "luật")),
]


def get_supabase() -> Client:
    settings.validate_required(require_allowed_emails=False)
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


def get_gemini() -> genai.Client:
    settings.validate_required(require_allowed_emails=False)
    return genai.Client(api_key=settings.gemini_api_key)


def compute_sha256(file_bytes: bytes) -> str:
    return hashlib.sha256(file_bytes).hexdigest()


def classify_doc_type(file_name: str, sample_text: str = "") -> str:
    haystack = f"{file_name} {sample_text[:2000]}".lower()
    for doc_type, keywords in DOC_TYPE_PATTERNS:
        if any(kw in haystack for kw in keywords):
            return doc_type
    return "khac"


def _ocr_pdf_with_gemini(file_bytes: bytes, gemini: genai.Client) -> str:
    resp = retry_gemini(
        lambda: gemini.models.generate_content(
            model=settings.gemini_generation_model,
            contents=[
                types.Part.from_bytes(data=file_bytes, mime_type="application/pdf"),
                "Trích xuất toàn bộ văn bản tiếng Việt/Anh từ bản scan PDF này. Giữ nguyên số liệu, bảng biểu ở dạng text rõ ràng, không thêm bình luận.",
            ],
        )
    )
    return (resp.text or "").strip()


def extract_segments(
    file_bytes: bytes,
    file_name: str,
    mime_type: str,
    gemini: genai.Client | None = None,
) -> list[dict[str, Any]]:
    """Trả về list các segment: [{'text': ..., 'page_number': int | None, 'sheet_name': str | None}]."""
    ext = file_name.lower().rsplit(".", 1)[-1] if "." in file_name else ""
    segments: list[dict[str, Any]] = []

    if mime_type == "application/pdf" or ext == "pdf":
        limit_hit = False
        has_text = False
        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            for idx, page in enumerate(reader.pages, start=1):
                try:
                    text = (page.extract_text() or "").strip()
                except (LimitReachedError, PdfReadError):
                    limit_hit = True
                    continue
                if text:
                    has_text = True
                    segments.append({"text": text, "page_number": idx, "sheet_name": None})
        except (LimitReachedError, PdfReadError):
            limit_hit = True
        if not has_text and limit_hit:
            raise LimitReachedError("CAD/vector PDF vượt giới hạn pypdf")
        if not has_text and gemini is not None:
            ocr_text = _ocr_pdf_with_gemini(file_bytes, gemini)
            if ocr_text:
                segments.append({"text": ocr_text, "page_number": 1, "sheet_name": None})

    elif (
        mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        or ext == "docx"
    ):
        document = docx.Document(io.BytesIO(file_bytes))
        lines = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    lines.append(row_text)
        if lines:
            segments.append({"text": "\n".join(lines), "page_number": 1, "sheet_name": None})

    elif (
        mime_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        or ext == "xlsx"
    ):
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = []
            for row in ws.iter_rows(values_only=True):
                vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if vals:
                    rows.append(" | ".join(vals))
            if rows:
                segments.append({"text": "\n".join(rows), "page_number": None, "sheet_name": sheet_name})
        wb.close()

    elif mime_type.startswith("text/") or ext == "txt":
        text = file_bytes.decode("utf-8", errors="ignore").strip()
        if text:
            segments.append({"text": text, "page_number": 1, "sheet_name": None})

    for seg in segments:
        seg["text"] = seg["text"].replace("\x00", "")
    return [seg for seg in segments if seg["text"].strip()]


def chunk_segments(
    segments: list[dict[str, Any]],
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    step = max(chunk_size - overlap, 1)
    for seg in segments:
        text = re.sub(r"\s+", " ", seg["text"]).strip()
        if not text:
            continue
        for start in range(0, len(text), step):
            piece = text[start : start + chunk_size].strip()
            if piece:
                chunks.append(
                    {
                        "content": piece,
                        "page_number": seg.get("page_number"),
                        "sheet_name": seg.get("sheet_name"),
                    }
                )
            if start + chunk_size >= len(text):
                break
    return chunks


def embed_texts(texts: list[str], gemini: genai.Client) -> list[list[float]]:
    if not texts:
        return []
    vectors: list[list[float]] = []
    batch_size = 50
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        resp = retry_gemini(
            lambda b=batch: gemini.models.embed_content(
                model=EMBEDDING_MODEL,
                contents=b,
                config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIM),
            )
        )
        for emb in resp.embeddings:
            vectors.append(list(emb.values))
        if i + batch_size < len(texts):
            time.sleep(0.5)
    return vectors


def ingest_document(
    file_bytes: bytes,
    file_name: str,
    mime_type: str,
    project_id: str | None,
    *,
    drive_file_id: str,
    drive_url: str | None = None,
    drive_path: str | None = None,
    drive_modified_at: str | None = None,
    is_shared_standards: bool = False,
    assignment_status: str = "manual",
    supabase: Client | None = None,
    gemini: genai.Client | None = None,
) -> dict[str, Any]:
    """Đọc, dedup SHA-256, chunk, embed 768 dims và lưu vào Supabase."""
    sb = supabase or get_supabase()
    gm = gemini or get_gemini()
    file_hash = compute_sha256(file_bytes)

    existing = (
        sb.table("documents")
        .select("id, file_name, sync_status")
        .eq("file_hash", file_hash)
        .eq("sync_status", "indexed")
        .limit(1)
        .execute()
    )
    if existing.data:
        return {
            "status": "duplicate",
            "file_name": file_name,
            "file_hash": file_hash,
            "duplicate_of": existing.data[0]["id"],
        }

    try:
        segments = extract_segments(file_bytes, file_name, mime_type, gemini=gm)
    except LimitReachedError:
        return {
            "status": "ignored",
            "file_name": file_name,
            "file_hash": file_hash,
            "error_message": "CAD/vector PDF vượt giới hạn pypdf",
        }
    if not segments:
        return {"status": "empty", "file_name": file_name, "file_hash": file_hash}

    sample_text = segments[0]["text"]
    doc_type = classify_doc_type(file_name, sample_text)
    chunks = chunk_segments(segments)

    doc_payload: dict[str, Any] = {
        "project_id": project_id,
        "drive_file_id": drive_file_id,
        "file_name": file_name,
        "mime_type": mime_type,
        "drive_path": drive_path,
        "drive_url": drive_url,
        "drive_modified_at": drive_modified_at,
        "file_hash": file_hash,
        "doc_type": doc_type,
        "sync_status": "indexed",
        "assignment_status": assignment_status if project_id else "unassigned",
    }
    doc_res = sb.table("documents").insert(doc_payload).execute()
    document_id = doc_res.data[0]["id"]

    embeddings = embed_texts([c["content"] for c in chunks], gm)
    chunk_rows = [
        {
            "document_id": document_id,
            "project_id": project_id,
            "chunk_index": idx,
            "content": c["content"].replace("\x00", ""),
            "embedding": vec,
            "doc_type": doc_type,
            "is_shared_standards": is_shared_standards,
            "page_number": c["page_number"],
        }
        for idx, (c, vec) in enumerate(zip(chunks, embeddings))
    ]
    if chunk_rows:
        try:
            sb.table("chunks").insert(chunk_rows).execute()
        except Exception as exc:  # noqa: BLE001
            sb.table("documents").update(
                {"sync_status": "error", "error_message": str(exc)[:500]}
            ).eq("id", document_id).execute()
            raise

    return {
        "status": "indexed",
        "document_id": document_id,
        "file_name": file_name,
        "doc_type": doc_type,
        "chunks_count": len(chunk_rows),
        "file_hash": file_hash,
    }
