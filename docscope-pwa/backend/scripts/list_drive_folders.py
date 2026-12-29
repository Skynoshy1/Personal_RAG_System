"""Liệt kê toàn bộ thư mục Google Drive chưa bị xóa (name | id | parents) bằng quyền drive.readonly."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
FOLDER_MIME = "application/vnd.google-apps.folder"


def get_drive_service():
    load_dotenv()
    creds_path = Path(os.getenv("GOOGLE_CREDENTIALS_PATH", "backend/credentials.json"))
    token_path = Path(os.getenv("GOOGLE_TOKEN_PATH", "backend/token.json"))

    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not creds_path.exists():
                raise FileNotFoundError(
                    f"Không tìm thấy {creds_path}. Hãy tải OAuth Desktop JSON đặt vào đường dẫn này."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("drive", "v3", credentials=creds)


def main() -> None:
    service = get_drive_service()
    folders: list[dict] = []
    page_token = None

    while True:
        resp = (
            service.files()
            .list(
                q=f"mimeType = '{FOLDER_MIME}' and trashed = false",
                fields="nextPageToken, files(id, name, parents)",
                pageSize=1000,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
                pageToken=page_token,
            )
            .execute()
        )
        folders.extend(resp.get("files", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    folders.sort(key=lambda f: f.get("name", "").casefold())
    print("name | id | parents")
    print("-" * 80)
    for f in folders:
        parents = ",".join(f.get("parents", []))
        print(f"{f.get('name', '')} | {f.get('id', '')} | {parents}")
    print(f"\nTổng cộng: {len(folders)} thư mục.")


if __name__ == "__main__":
    main()
