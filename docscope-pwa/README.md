# docscope-pwa

Strict-Scope RAG PWA cho hồ sơ xây dựng: đồng bộ chỉ đọc từ Google Drive vào Supabase pgvector (`gemini-embedding-001`, 768 dims) và trả lời bằng Gemini API.

## Thiết lập nhanh (Backend)

1. Tạo và kích hoạt virtualenv (Windows PowerShell):
   ```powershell
   cd docscope-pwa
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. Cài dependencies:
   ```powershell
   pip install -r backend/requirements.txt
   ```
3. Tạo file `.env` từ `.env.example` và điền `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY`, `ALLOWED_EMAILS`.
4. Tạo OAuth 2.0 Client ID loại **Desktop App** trên Google Cloud Console (bật Google Drive API), tải file JSON về và đặt tại `backend/credentials.json`.
5. Chạy script liệt kê toàn bộ thư mục Google Drive (quyền chỉ đọc `drive.readonly`) để lấy đúng `name` và `folder_id` thật:
   ```powershell
   python backend/scripts/list_drive_folders.py
   ```
6. Điền các `folder_id` thật vào `backend/config/folders.yaml` (thay thế `TODO_FOLDER_ID`).

## Chạy API stub

```powershell
uvicorn backend.app.main:app --reload
```
