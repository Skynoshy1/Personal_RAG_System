# Project Context — DocScope PWA

## Mục tiêu
Xây dựng **Strict-Scope RAG PWA** để giúp ba của tôi (người dùng không chuyên kỹ thuật, hay đi công trường, thao tác chủ yếu trên **điện thoại**, laptop văn phòng bình thường) tra cứu nhanh hồ sơ công trình từ Google Drive mà **không bị AI tự lấy kèm các file "gần liên quan" ngoài phạm vi**. Đồng thời là một project cá nhân sạch đẹp để đưa vào portfolio.

## Vấn đề cốt lõi cần giải quyết
Trước đây khi hỏi AI, model thường kéo thêm tài liệu gần giống từ nơi khác gây bực và mất kiểm soát. Vì vậy mọi câu truy vấn bắt buộc phải **khóa cứng theo đúng phạm vi được chọn ngay từ tầng database**.

## 7 phạm vi đã chốt (đã seed vào Supabase)
| project_id | Tên hiển thị | Gợi ý nguồn Drive | Ghi chú |
| --- | --- | --- | --- |
| `kha_van_can` | Kha Van Can | `My Laptop / 1274 KHA VAN CAN` | Độc lập |
| `ks_tam_vu` | KS Tâm Vũ | `My Laptop / 801.75 XVNT KS TAM VU` | Độc lập |
| `gamuda_skybridge` | Gamuda Skybridge | `My Laptop / 10G.Gamuda SkyBridge` | Độc lập |
| `gamuda_hight_rise` | Gamuda Hight Rise | `My Laptop / 10F.Gamuda Hight Rise...` | Độc lập |
| `btecons_admin` | Quản trị & Nhân sự Btecons | `My Laptop / 01. ADMIN` | Độc lập |
| `bqt_mizuki` | BQT Chung cư Mizuki | `Drive của tôi / 01_BQT_FLORA_MIZUKI...` | Độc lập (chưa gộp `00 Mizuki MP1.2 ( BQT)` bên `My Laptop`) |
| `tcvn_shared` | Tiêu chuẩn & Pháp luật VN | `Drive của tôi / 00_KHO_TCVN...` | `is_shared_standards = true`, **mặc định TẮT** |

**Blacklist (bỏ qua hoàn toàn):** `03_TAI_LIEU_CA_NHAN`, `Dịch vụ sao lưu của Android`, `PIC`.

## Tiến độ hiện tại
- [x] Chặng 1: Tạo Supabase, chạy `schema.sql` (bật RLS) và seed 7 phạm vi.
- [ ] Chặng 2: Tạo cấu trúc repo, lấy `folder_id` thật qua `list_drive_folders.py`, viết `drive_sync.py` + `ingest.py`.
- [ ] Chặng 3: Hoàn thiện API FastAPI `/ask`, `/projects`, `/inbox`, `/sync` + auth whitelist Gmail.
- [ ] Chặng 4: Dựng PWA 2 màn hình siêu thoáng cho điện thoại + test thực tế trên điện thoại ba.
