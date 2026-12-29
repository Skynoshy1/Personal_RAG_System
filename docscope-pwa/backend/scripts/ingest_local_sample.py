"""Nạp thử tài liệu local vào Supabase khi chưa có token.json của Google Drive.

Ví dụ:
  python backend/scripts/ingest_local_sample.py --project kha_van_can --path sample.pdf
"""

from __future__ import annotations

import argparse
import mimetypes
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.ingest import get_supabase, ingest_document  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest 1 file local mẫu vào Supabase")
    parser.add_argument("--project", required=True, help="project code (vd: kha_van_can)")
    parser.add_argument("--path", required=True, help="Đường dẫn tới file PDF/DOCX/XLSX/TXT")
    args = parser.parse_args()

    file_path = Path(args.path)
    if not file_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file: {file_path}")

    sb = get_supabase()
    proj = sb.table("projects").select("id, is_shared_standards").eq("id", args.project).limit(1).execute()
    if not proj.data:
        raise ValueError(f"Không tìm thấy project id='{args.project}' trong bảng projects.")

    mime_type, _ = mimetypes.guess_type(str(file_path))
    mime_type = mime_type or "application/octet-stream"

    result = ingest_document(
        file_bytes=file_path.read_bytes(),
        file_name=file_path.name,
        mime_type=mime_type,
        project_id=proj.data[0]["id"],
        drive_file_id=f"local:{file_path.name}",
        drive_url=None,
        drive_path=str(file_path),
        is_shared_standards=bool(proj.data[0].get("is_shared_standards", False)),
        assignment_status="manual",
        supabase=sb,
    )
    print(result)


if __name__ == "__main__":
    main()
