"""Quét đệ quy Google Drive API (OAuth drive.readonly) + blacklist + export Docs/Sheets + gọi ingest."""

from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from .config import settings
from .ingest import QuotaExhaustedError, get_gemini, get_supabase, ingest_document

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
FOLDER_MIME = "application/vnd.google-apps.folder"
EXPORT_MAP = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".docx",
    ),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xlsx",
    ),
}


def get_drive_service():
    creds_path = Path(settings.google_credentials_path)
    token_path = Path(settings.google_token_path)

    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not creds_path.exists():
                raise FileNotFoundError(
                    f"Không tìm thấy {creds_path}. Cần OAuth Desktop JSON để đồng bộ Drive."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("drive", "v3", credentials=creds)


def _is_blacklisted(name: str, blacklist_prefixes: list[str]) -> bool:
    return any(name.startswith(prefix) for prefix in blacklist_prefixes)


def _download_file(service, file_id: str, mime_type: str, file_name: str) -> tuple[bytes, str, str]:
    buf = io.BytesIO()
    if mime_type in EXPORT_MAP:
        export_mime, ext = EXPORT_MAP[mime_type]
        request = service.files().export_media(fileId=file_id, mimeType=export_mime)
        if not file_name.lower().endswith(ext):
            file_name = f"{file_name}{ext}"
        final_mime = export_mime
    else:
        request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
        final_mime = mime_type

    downloader = MediaIoBaseDownload(buf, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buf.getvalue(), final_mime, file_name


def _is_ignored(name: str, path: str, ignore_patterns: list[str], ignore_path_keywords: list[str]) -> bool:
    name_upper = name.upper()
    path_upper = path.upper()
    if any(pat.upper() in name_upper for pat in ignore_patterns):
        return True
    if any(kw.upper() in path_upper for kw in ignore_path_keywords):
        return True
    return False


def _walk_folder(
    service,
    folder_id: str,
    prefix_path: str,
    blacklist_prefixes: list[str],
    allowed_mime_types: set[str],
    ignore_patterns: list[str] | None = None,
    ignore_path_keywords: list[str] | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    ignore_patterns = ignore_patterns or []
    ignore_path_keywords = ignore_path_keywords or []
    page_token = None
    while True:
        resp = (
            service.files()
            .list(
                q=f"'{folder_id}' in parents and trashed = false",
                fields="nextPageToken, files(id, name, mimeType, webViewLink, modifiedTime)",
                pageSize=200,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
                pageToken=page_token,
            )
            .execute()
        )
        for item in resp.get("files", []):
            name = item.get("name", "")
            if _is_blacklisted(name, blacklist_prefixes):
                logger.info("Bỏ qua theo blacklist: %s", name)
                continue
            item_path = f"{prefix_path}/{name}" if prefix_path else name
            if item.get("mimeType") == FOLDER_MIME:
                if any(kw.upper() in item_path.upper() for kw in ignore_path_keywords):
                    logger.info("Bỏ qua thư mục rác: %s", item_path)
                    continue
                results.extend(
                    _walk_folder(
                        service,
                        item["id"],
                        item_path,
                        blacklist_prefixes,
                        allowed_mime_types,
                        ignore_patterns,
                        ignore_path_keywords,
                    )
                )
            elif item.get("mimeType") in allowed_mime_types:
                if _is_ignored(name, item_path, ignore_patterns, ignore_path_keywords):
                    logger.info("Bỏ qua file vỏ bọc/rác: %s", item_path)
                    continue
                item["drive_path"] = item_path
                results.append(item)
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return results


def sync_drive_scopes(
    config: dict[str, Any],
    *,
    only_project_id: str | None = None,
    dry_run: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    projects_map = config.get("projects") or {}
    blacklist_prefixes = config.get("blacklist_prefixes", [])
    ignore_patterns = config.get("ignore_filename_patterns", [])
    ignore_path_keywords = config.get("ignore_path_keywords", [])
    allowed_mime_types = set(config.get("allowed_mime_types", []))

    if only_project_id:
        if only_project_id not in projects_map:
            return {
                "status": "error",
                "message": f"Không tìm thấy project '{only_project_id}' trong folders.yaml.",
                "pending_folder_ids": [],
                "synced": [],
            }
        items = [(only_project_id, projects_map[only_project_id])]
    else:
        items = list(projects_map.items())

    pending = [
        pid
        for pid, cfg in items
        if not cfg.get("folder_id") or cfg.get("folder_id") == "TODO_FOLDER_ID"
    ]
    active_scopes = [
        (pid, cfg)
        for pid, cfg in items
        if cfg.get("folder_id") and cfg.get("folder_id") != "TODO_FOLDER_ID"
    ]

    if pending:
        logger.warning("Các scope chưa có folder_id thật (bỏ qua): %s", ", ".join(pending))
    if not active_scopes:
        return {
            "status": "skipped",
            "message": "Chưa có folder_id thật nào trong folders.yaml.",
            "pending_folder_ids": pending,
            "synced": [],
        }

    service = get_drive_service()
    if dry_run:
        found: list[dict[str, Any]] = []
        for project_id, scope in active_scopes:
            files = _walk_folder(
                service,
                scope["folder_id"],
                scope.get("name", project_id),
                blacklist_prefixes,
                allowed_mime_types,
            )
            for f in files:
                found.append(
                    {
                        "project_id": project_id,
                        "file_name": f.get("name"),
                        "mime_type": f.get("mimeType"),
                        "drive_path": f.get("drive_path"),
                    }
                )
        return {
            "status": "dry_run",
            "pending_folder_ids": pending,
            "total_files": len(found),
            "files": found,
        }

    sb = get_supabase()
    gm = get_gemini()
    synced: list[dict[str, Any]] = []
    processed = 0

    counts = {"indexed": 0, "duplicate": 0, "ignored": 0, "skipped": 0, "error": 0}
    quota_hit = False

    for project_id, scope in active_scopes:
        if quota_hit or (limit is not None and processed >= limit):
            break
        folder_id = scope["folder_id"]
        is_shared = bool(scope.get("is_shared_standards", False))

        proj_res = sb.table("projects").select("id").eq("id", project_id).limit(1).execute()
        if not proj_res.data:
            logger.warning("Không tìm thấy project id=%s trong Supabase, bỏ qua.", project_id)
            continue

        files = _walk_folder(
            service,
            folder_id,
            scope.get("name", project_id),
            blacklist_prefixes,
            allowed_mime_types,
            ignore_patterns,
            ignore_path_keywords,
        )
        total = len(files)
        for idx, f in enumerate(files, start=1):
            if limit is not None and processed >= limit:
                break
            fname = f.get("name", "")
            drive_mod = f.get("modifiedTime")
            existing_doc = (
                sb.table("documents")
                .select("id, sync_status, drive_modified_at")
                .eq("drive_file_id", f["id"])
                .limit(1)
                .execute()
                .data
            )
            if existing_doc:
                rec = existing_doc[0]
                old_mod = rec.get("drive_modified_at") or ""
                if rec.get("sync_status") in ("indexed", "duplicate", "ignored") and (
                    not drive_mod or old_mod >= drive_mod
                ):
                    counts["skipped"] += 1
                    print(f"[{idx}/{total}] {fname} -> skipped ({rec.get('sync_status')})", flush=True)
                    synced.append({"status": "skipped_unchanged", "file_name": fname})
                    continue
            try:
                data, final_mime, final_name = _download_file(service, f["id"], f["mimeType"], fname)
                res = ingest_document(
                    file_bytes=data,
                    file_name=final_name,
                    mime_type=final_mime,
                    project_id=project_id,
                    drive_file_id=f["id"],
                    drive_url=f.get("webViewLink"),
                    drive_path=f.get("drive_path"),
                    drive_modified_at=drive_mod,
                    is_shared_standards=is_shared,
                    assignment_status="auto_folder",
                    supabase=sb,
                    gemini=gm,
                )
                status = res.get("status", "unknown")
                if status == "indexed":
                    counts["indexed"] += 1
                    print(f"[{idx}/{total}] {final_name} -> indexed ({res.get('chunks_count', 0)} chunks)", flush=True)
                elif status == "duplicate":
                    counts["duplicate"] += 1
                    print(f"[{idx}/{total}] {final_name} -> duplicate", flush=True)
                elif status == "ignored":
                    counts["ignored"] += 1
                    reason = res.get("error_message") or "ignored"
                    print(f"[{idx}/{total}] {final_name} -> ignored ({reason})", flush=True)
                else:
                    print(f"[{idx}/{total}] {final_name} -> {status}", flush=True)
                synced.append(res)
                processed += 1
            except QuotaExhaustedError:
                print("Đã chạm quota ngày của Gemini API, dừng sync an toàn.", flush=True)
                quota_hit = True
                break
            except Exception as exc:  # noqa: BLE001
                logger.exception("Lỗi sync file %s: %s", fname, exc)
                counts["error"] += 1
                print(f"[{idx}/{total}] {fname} -> error ({exc})", flush=True)
                synced.append({"status": "error", "file_name": fname, "error": str(exc)})
                processed += 1

    print(
        f"Tổng hợp: indexed={counts['indexed']}, duplicate={counts['duplicate']}, "
        f"ignored={counts['ignored']}, skipped={counts['skipped']}, error={counts['error']}",
        flush=True,
    )

    return {
        "status": "quota_exhausted" if quota_hit else "ok",
        "pending_folder_ids": pending,
        "synced_count": len(synced),
        "summary": counts,
        "synced": synced,
    }
