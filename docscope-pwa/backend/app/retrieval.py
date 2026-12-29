"""Strict-Scope RAG retrieval qua RPC match_chunks_strict + trả lời tiếng Việt bằng Gemini."""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException, status

from .config import settings
from .ingest import embed_texts, get_gemini, get_supabase, retry_gemini

NOT_FOUND_MSG = "Không tìm thấy thông tin phù hợp trong phạm vi dự án đang chọn."


def _fetch_active_notes(sb, user_email: str, project_id: str) -> list[dict[str, Any]]:
    rows = (
        sb.table("project_notes")
        .select("id, project_id, content, created_at")
        .eq("user_email", user_email)
        .eq("is_active", True)
        .order("created_at", desc=False)
        .execute()
        .data
        or []
    )
    return [r for r in rows if r.get("project_id") in (project_id, None)]


def _save_note_if_new(sb, user_email: str, project_id: str | None, content: str) -> str | None:
    cleaned = content.strip()
    if not cleaned:
        return None
    existing = _fetch_active_notes(sb, user_email, project_id or "")
    for n in existing:
        if (n.get("content") or "").strip().lower() == cleaned.lower() and n.get("project_id") == project_id:
            return None
    sb.table("project_notes").insert(
        {
            "user_email": user_email,
            "project_id": project_id,
            "content": cleaned,
            "is_active": True,
        }
    ).execute()
    return cleaned


def search_strict(
    query_text: str,
    target_project_id: str,
    *,
    user_email: str = "",
    include_standards: bool = False,
    filter_doc_types: list[str] | None = None,
    match_count: int = 8,
    min_similarity: float = 0.55,
) -> dict[str, Any]:
    project_id = (target_project_id or "").strip()
    if not project_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="target_project_id là bắt buộc cho mọi truy vấn Strict-Scope.",
        )

    sb = get_supabase()
    gm = get_gemini()

    query_embedding = embed_texts([query_text], gm)[0]
    rpc_params: dict[str, Any] = {
        "query_text": query_text,
        "query_embedding": query_embedding,
        "target_project_id": project_id,
        "include_standards": include_standards,
        "filter_doc_types": filter_doc_types or None,
        "match_count": match_count,
        "min_similarity": min_similarity,
    }
    res = sb.rpc("match_chunks_strict", rpc_params).execute()
    rows: list[dict[str, Any]] = res.data or []

    if not rows:
        if user_email:
            sb.table("chat_messages").insert(
                [
                    {"user_email": user_email, "project_id": project_id, "role": "user", "content": query_text, "sources": []},
                    {"user_email": user_email, "project_id": project_id, "role": "assistant", "content": NOT_FOUND_MSG, "sources": []},
                ]
            ).execute()
        return {
            "answer": NOT_FOUND_MSG,
            "sources": [],
            "include_standards": include_standards,
            "saved_note": None,
        }

    notes = _fetch_active_notes(sb, user_email, project_id) if user_email else []
    notes_section = ""
    if notes:
        bullet_notes = "\n".join(f"- {n.get('content', '')}" for n in notes if n.get("content"))
        notes_section = f"CÁC LƯU Ý / DẶN DÒ BẮT BUỘC PHẢI TUÂN THEO:\n{bullet_notes}\n\n"

    context_blocks = []
    for i, r in enumerate(rows, start=1):
        fname = r.get("file_name", "Không rõ tên file")
        page = r.get("page_number")
        label = f"{fname} - Trang {page}" if page else fname
        context_blocks.append(f"[{i}] [{label}]\n{r.get('content', '')}")

    prompt = (
        "Bạn là trợ lý tra cứu hồ sơ xây dựng. "
        "Hãy trả lời câu hỏi bằng tiếng Việt rõ ràng, ngắn gọn, tự nhiên, CHỈ dựa trên các đoạn trích dẫn bên dưới. "
        "TUYỆT ĐỐI KHÔNG chèn tên file, số trang hay ngoặc vuông [tên file...] vào giữa các câu hoặc từng gạch đầu dòng. "
        f"Nếu các đoạn trích dẫn không đủ để trả lời, hãy trả lời đúng câu: {NOT_FOUND_MSG} (và không ghi dòng SOURCES_USED:).\n"
        "Nếu có trả lời, ở dòng cuối cùng riêng biệt, ghi đúng 1 dòng theo định dạng:\n"
        "SOURCES_USED: ten_file_1 | ten_file_2\n"
        "(chỉ liệt kê tên file thực sự đã dùng để trả lời).\n"
        "Ngoài ra, CHỈ KHI câu hỏi mới của người dùng có chứa dặn dò, lưu ý lâu dài hoặc chỉnh sửa cách trả lời/ưu tiên tài liệu "
        "(vd: 'lưu ý...', 'nhớ giúp...', 'lần sau...', 'từ giờ...'), hãy ghi thêm 1 dòng cuối:\n"
        "SAVE_NOTE: <nội dung ngắn gọn>\n"
        "(hoặc SAVE_NOTE_GLOBAL: <nội dung> nếu áp dụng chung cho mọi dự án). KHÔNG tạo note cho câu hỏi tra cứu thông thường.\n\n"
        f"{notes_section}"
        f"NGỮ CẢNH:\n{chr(10).join(context_blocks)}\n\n"
        f"CÂU HỎI: {query_text}"
    )
    gen = retry_gemini(
        lambda: gm.models.generate_content(model=settings.gemini_generation_model, contents=prompt)
    )
    raw_answer = (gen.text or "").strip() or NOT_FOUND_MSG

    # Tách dòng SOURCES_USED: và SAVE_NOTE(_GLOBAL): ra khỏi answer
    used_files: list[str] = []
    answer_lines: list[str] = []
    pending_note: tuple[str | None, str] | None = None
    for line in raw_answer.splitlines():
        m = re.match(r"^\s*SOURCES_USED\s*:\s*(.*)$", line, re.IGNORECASE)
        if m:
            raw_list = m.group(1).strip()
            if raw_list:
                used_files.extend([f.strip().lower() for f in raw_list.split("|") if f.strip()])
            continue
        m_global = re.match(r"^\s*SAVE_NOTE_GLOBAL\s*:\s*(.+)$", line, re.IGNORECASE)
        if m_global:
            pending_note = (None, m_global.group(1).strip())
            continue
        m_note = re.match(r"^\s*SAVE_NOTE\s*:\s*(.+)$", line, re.IGNORECASE)
        if m_note:
            pending_note = (project_id, m_note.group(1).strip())
            continue
        answer_lines.append(line)

    answer = "\n".join(answer_lines).strip()
    # Dọn sạch mọi [...] hoặc [[...]] còn chứa phần mở rộng file trong answer
    answer = re.sub(
        r"\[\[?[^\[\]]*\.(?:pdf|docx|xlsx|txt)[^\[\]]*\]?\]",
        "",
        answer,
        flags=re.IGNORECASE,
    )
    answer = re.sub(r"[ \t]{2,}", " ", answer)
    answer = re.sub(r" +([,.;:!?])", r"\1", answer).strip() or NOT_FOUND_MSG

    seen: set[tuple[str, Any]] = set()
    all_sources: list[dict[str, Any]] = []
    for r in rows:
        key = (r.get("file_name", ""), r.get("page_number"))
        if key in seen:
            continue
        seen.add(key)
        all_sources.append(
            {
                "file_name": r.get("file_name"),
                "drive_url": r.get("drive_url"),
                "page_number": r.get("page_number"),
                "doc_type": r.get("doc_type"),
                "similarity": r.get("similarity"),
            }
        )

    if answer == NOT_FOUND_MSG:
        sources = []
    elif used_files:
        sources = [
            s
            for s in all_sources
            if s.get("file_name") and any(u in s["file_name"].lower() or s["file_name"].lower() in u for u in used_files)
        ]
        if not sources:
            sources = all_sources[:1]
    else:
        sources = all_sources[:1]

    saved_note: str | None = None
    if user_email and pending_note is not None:
        saved_note = _save_note_if_new(sb, user_email, pending_note[0], pending_note[1])

    if user_email:
        sb.table("chat_messages").insert(
            [
                {"user_email": user_email, "project_id": project_id, "role": "user", "content": query_text, "sources": []},
                {"user_email": user_email, "project_id": project_id, "role": "assistant", "content": answer, "sources": sources},
            ]
        ).execute()

    return {
        "answer": answer,
        "sources": sources,
        "include_standards": include_standards,
        "saved_note": saved_note,
    }
