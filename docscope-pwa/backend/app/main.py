"""FastAPI MVP cho docscope-pwa."""

import os

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .auth import require_allowed_email
from .config import load_folders_config, settings
from .drive_sync import sync_drive_scopes
from .ingest import get_supabase
from .retrieval import search_strict

app = FastAPI(title="docscope-pwa API", version="0.2.0")

_extra_origins = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_extra_origins,
    allow_origin_regex=r"^(http://(localhost|127\.0\.0\.1):\d+|https://.*\.trycloudflare\.com)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AskRequest(BaseModel):
    project_id: str = Field(..., min_length=1)
    query: str = Field(..., min_length=1)
    doc_types: list[str] | None = None
    include_standards: bool = False


class AssignInboxRequest(BaseModel):
    project_id: str = Field(..., min_length=1)


class CreateNoteRequest(BaseModel):
    project_id: str | None = None
    content: str = Field(..., min_length=1)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/projects")
def list_projects(_: str = Depends(require_allowed_email)) -> dict:
    sb = get_supabase()
    projects = (
        sb.table("projects")
        .select("id, name, is_shared_standards")
        .eq("is_active", True)
        .execute()
        .data
        or []
    )
    docs = (
        sb.table("documents")
        .select("project_id")
        .eq("sync_status", "indexed")
        .execute()
        .data
        or []
    )
    counts: dict[str, int] = {}
    for d in docs:
        pid = d.get("project_id")
        if pid:
            counts[pid] = counts.get(pid, 0) + 1
    for p in projects:
        p["indexed_count"] = counts.get(p["id"], 0)
    return {"projects": projects}


@app.post("/ask")
def ask(req: AskRequest, user_email: str = Depends(require_allowed_email)) -> dict:
    return search_strict(
        query_text=req.query,
        target_project_id=req.project_id,
        user_email=user_email,
        include_standards=req.include_standards,
        filter_doc_types=req.doc_types,
    )


@app.get("/chat/history")
def get_chat_history(project_id: str, user_email: str = Depends(require_allowed_email)) -> dict:
    sb = get_supabase()
    rows = (
        sb.table("chat_messages")
        .select("id, role, content, sources, created_at")
        .eq("user_email", user_email)
        .eq("project_id", project_id)
        .order("created_at", desc=False)
        .execute()
        .data
        or []
    )
    return {"messages": rows}


@app.delete("/chat/history")
def delete_chat_history(project_id: str, user_email: str = Depends(require_allowed_email)) -> dict:
    sb = get_supabase()
    sb.table("chat_messages").delete().eq("user_email", user_email).eq("project_id", project_id).execute()
    return {"status": "deleted", "project_id": project_id}


@app.get("/notes")
def list_notes(project_id: str, user_email: str = Depends(require_allowed_email)) -> dict:
    sb = get_supabase()
    rows = (
        sb.table("project_notes")
        .select("id, project_id, content, is_active, created_at")
        .eq("user_email", user_email)
        .eq("is_active", True)
        .order("created_at", desc=False)
        .execute()
        .data
        or []
    )
    filtered = [r for r in rows if r.get("project_id") in (project_id, None)]
    return {"notes": filtered}


@app.post("/notes")
def create_note(req: CreateNoteRequest, user_email: str = Depends(require_allowed_email)) -> dict:
    sb = get_supabase()
    res = (
        sb.table("project_notes")
        .insert(
            {
                "user_email": user_email,
                "project_id": req.project_id,
                "content": req.content.strip(),
                "is_active": True,
            }
        )
        .execute()
    )
    return {"note": res.data[0] if res.data else None}


@app.delete("/notes/{note_id}")
def delete_note(note_id: str, user_email: str = Depends(require_allowed_email)) -> dict:
    sb = get_supabase()
    sb.table("project_notes").update({"is_active": False}).eq("id", note_id).eq(
        "user_email", user_email
    ).execute()
    return {"status": "deleted", "note_id": note_id}


@app.get("/inbox")
def inbox(_: str = Depends(require_allowed_email)) -> dict:
    sb = get_supabase()
    files = (
        sb.table("documents")
        .select("id, file_name, mime_type, drive_path, drive_url, doc_type, assignment_status")
        .eq("assignment_status", "unassigned")
        .execute()
        .data
        or []
    )
    return {"unclassified_files": files}


@app.post("/inbox/{document_id}/assign")
def assign_inbox(
    document_id: str,
    req: AssignInboxRequest,
    _: str = Depends(require_allowed_email),
) -> dict:
    sb = get_supabase()
    proj = sb.table("projects").select("id, is_shared_standards").eq("id", req.project_id).limit(1).execute()
    if not proj.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy project_id.")
    is_shared = bool(proj.data[0].get("is_shared_standards", False))

    sb.table("documents").update(
        {"project_id": req.project_id, "assignment_status": "manual"}
    ).eq("id", document_id).execute()
    sb.table("chunks").update(
        {"project_id": req.project_id, "is_shared_standards": is_shared}
    ).eq("document_id", document_id).execute()
    return {"status": "assigned", "document_id": document_id, "project_id": req.project_id}


@app.post("/sync")
def sync(_: str = Depends(require_allowed_email)) -> dict:
    cfg = load_folders_config(settings.folders_config_path)
    return sync_drive_scopes(cfg)
