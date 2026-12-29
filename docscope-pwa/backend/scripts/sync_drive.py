"""Quét và đồng bộ Google Drive vào Supabase theo backend/config/folders.yaml.

Ví dụ:
  python backend/scripts/sync_drive.py --project kha_van_can --dry-run
  python backend/scripts/sync_drive.py --project kha_van_can --limit 5
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import load_folders_config, settings  # noqa: E402
from backend.app.drive_sync import sync_drive_scopes  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Đồng bộ Google Drive vào Supabase")
    parser.add_argument("--project", default=None, help="Chỉ quét 1 project id (vd: kha_van_can)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ liệt kê file tìm được, không tải, không gọi Gemini, không ghi Supabase",
    )
    parser.add_argument("--limit", type=int, default=None, help="Giới hạn số file ingest tối đa")
    args = parser.parse_args()

    cfg = load_folders_config(settings.folders_config_path)
    result = sync_drive_scopes(
        cfg,
        only_project_id=args.project,
        dry_run=args.dry_run,
        limit=args.limit,
    )

    if args.dry_run:
        files = result.get("files", [])
        for f in files:
            print(f"[{f['project_id']}] {f['file_name']} | {f['mime_type']} | {f['drive_path']}")
        print(f"\nTổng cộng: {result.get('total_files', len(files))} file.")
        if result.get("status") != "dry_run":
            print(f"Trạng thái: {result}")
    else:
        print(result)


if __name__ == "__main__":
    main()
