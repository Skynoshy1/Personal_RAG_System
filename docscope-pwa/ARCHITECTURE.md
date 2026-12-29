# Architecture Contract

## Tech Stack
- **Frontend (PWA):** Vite + React + TypeScript, `manifest.json` hỗ trợ Add to Home Screen. Host miễn phí (Cloudflare Pages / Vercel).
- **Backend:** Python FastAPI (gọn nhẹ, REST JSON).
- **Database & Hybrid Search:** Supabase PostgreSQL + `pgvector` + `unaccent` FTS (đã bật RLS).
- **Embedding & LLM:** Google Gemini API (`gemini-embedding-001` với **`output_dimensionality=768`** — bắt buộc khớp cột `embedding vector(768)` trong DB).
- **Google Drive Sync:** OAuth 2.0 Desktop App (`drive.readonly`) để đọc được cả `My Laptop` và `Drive của tôi`.

## Data & Sync Rules
- **Khử trùng lặp:** Tính `SHA-256` nội dung file (`documents.file_hash`) trước khi chunk/embed; nếu hash đã tồn tại ở trạng thái `indexed` thì đánh dấu `duplicate` và bỏ qua.
- **File chưa thuộc `folder_id` nào:** Gán `assignment_status = 'unassigned'` (hoặc gợi ý bằng AI `auto_ai` để duyệt ở tab `File mới / Chưa phân loại`), không tự nhét bừa vào dự án đang chạy.
- **Định dạng hỗ trợ MVP:** PDF (kèm OCR cho bản scan bằng Gemini), Google Docs, Google Sheets, DOCX, XLSX.
- **Bảo mật:** Whitelist Gmail (`ALLOWED_EMAILS`) chỉ cho phép đúng email của ba và tôi.

## PWA Contract (2 màn hình duy nhất)
1. **Hỏi đáp (`/`)**: Bộ chọn 1 dự án bắt buộc + dòng trạng thái `"Đang khóa trong: <Tên dự án> · N file"` + chip lọc `doc_type` tùy chọn + toggle `Kèm Tiêu chuẩn & Pháp luật VN` (TẮT sẵn) + ô nhập & nút micro + câu trả lời kèm danh sách file nguồn bấm mở Drive.
2. **File chưa phân loại (`/inbox`)**: Danh sách file `unassigned`, mỗi dòng có 1 nút gán vào đúng dự án.
