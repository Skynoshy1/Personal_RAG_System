# Hard Rules for AI Coding Agents

## 1. Không đoán mò & không tự bịa dữ liệu
- **TUYỆT ĐỐI KHÔNG** tự đoán tên đầy đủ hay `folder_id` của các thư mục bị cắt dấu `...` trên Google Drive. Chỉ dùng `folder_id` thật lấy từ `list_drive_folders.py`.
- Không tự gộp `00 Mizuki MP1.2 ( BQT)` vào `bqt_mizuki` hay đụng tới `99_ONEDRIVE_DONG_BO_...` khi chưa có xác nhận.
- Không tự suy diễn cấu trúc file hoặc cột dữ liệu nếu chưa đọc file thật trong repo.

## 2. Bảo vệ phạm vi truy vấn (Strict-Scope Isolation)
- Mọi truy vấn RAG **bắt buộc** đi qua RPC `match_chunks_strict` với `target_project_id` rõ ràng.
- **Không** tạo chế độ "Tìm tất cả dự án" làm mặc định trên backend hay UI.
- `include_standards` (kho `tcvn_shared`) phải có giá trị **mặc định là `false`**.
- Luôn áp ngưỡng `min_similarity` (mặc định `0.55`) để cắt đoạn điểm thấp.
- Prompt trả lời bắt buộc chỉ dùng đúng chunk được truy xuất, kèm **tên file + số trang + link Drive**; không có thì báo rõ không tìm thấy trong phạm vi đang chọn.

## 3. Bảo vệ Database & Secrets
- **CẤM** chạy `DROP TABLE`, `TRUNCATE`, `DELETE` toàn bảng hoặc tắt RLS trên Supabase.
- `SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY`, `credentials.json`, `token.json` chỉ nằm ở backend và `.gitignore` — **TUYỆT ĐỐI KHÔNG** hardcode hoặc đưa sang frontend.
- Quyền Google Drive API chỉ dùng `https://www.googleapis.com/auth/drive.readonly` (chỉ đọc, không sửa/xóa/di chuyển file của ba).

## 4. Kỷ luật code & phạm vi thay đổi
- Giữ stack gọn nhẹ, chi phí gần 0đ; **không** tự thêm service nặng (Redis, Celery, Docker Compose phức tạp, LangChain cồng kềnh) khi chưa hỏi.
- Làm từng bước nhỏ theo đúng chặng yêu cầu; chỉ sửa đúng file liên quan, không tự refactor lan man.
- Thiếu thông tin quan trọng (ví dụ `folder_id`, quyết định gộp folder, API key) thì **dừng lại hỏi**, không tự chế placeholder giả rồi báo hoàn tất.
- Giao diện PWA phải tối ưu cho **màn hình điện thoại, chữ rõ, ít nút, người lớn tuổi dùng dễ** — không nhồi dashboard kỹ thuật lên màn hình của ba.
