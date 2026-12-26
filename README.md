# Personal Finance AI – Backend

FastAPI + SQLAlchemy 2.0 (async) + PostgreSQL + LiteLLM.

## Chạy
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                           # điền DATABASE_URL, SECRET_KEY, khoá API của LLM
alembic upgrade head                           # tạo bảng (Phần 3 KHÔNG thêm bảng mới)
python -m scripts.tao_quan_tri admin@congty.vn # quản trị viên đầu tiên
python -m scripts.kiem_tra_llm                 # KIỂM TRA CẤU HÌNH AI
uvicorn app.main:app                           # Swagger: http://localhost:8000/docs
FE: npx expo start
Build: eas build -p android --profile preview
```
> PostgreSQL dùng locale UTF-8 (vd `en_US.UTF-8`) để `ILIKE`/sắp xếp tiếng Việt đúng.

## Test
```bash
pytest
TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/finance_test pytest   
```
208 test trên PostgreSQL / 205 + 3 skip trên SQLite. Test AI dùng LLM giả có kịch bản; `tests/test_litellm_wire.py` chạy
**LiteLLM thật** vào một server giả mô phỏng giao thức Anthropic (xem "Đã/chưa kiểm chứng").

## API (`/api/v1`)
Phần 1–2 xem bảng cũ: Xác thực · Người dùng · Ví · Danh mục · Giao dịch · Ngân sách · Dashboard · Thông báo · Quản trị. Phần 3:

| Endpoint | Mô tả |
|---|---|
| `POST /ai/nhap-nhanh` | Nhập giao dịch bằng câu tự do. Body: `{"van_ban", "ma_vi"?, "tu_dong_luu"=true}` |
| `POST /ai/tro-ly/chat` | Chat với trợ lý, **trả lời dạng SSE** (xem hợp đồng bên dưới) |
| `GET /ai/tro-ly/phien` · `GET·PATCH·DELETE /ai/tro-ly/phien/{id}` | Quản lý phiên hội thoại + tin nhắn |
| `POST /ai/phan-tich` · `GET /ai/phan-tich` · `PATCH·DELETE /ai/phan-tich/{id}` | Báo cáo AI (hành vi / đề xuất chi tiêu / kế hoạch tiết kiệm) lưu vào `AIPhanTich` |

### (a) Nhập nhanh — `POST /ai/nhap-nhanh`
`"hôm nay ăn trưa 50k"` → AI trích xuất → **server kiểm tra lại** → `trang_thai`:
- `DA_LUU`: chắc chắn → đã lưu (đi qua đúng service của API thủ công: số dư, cảnh báo ngân sách hoạt động như thường). Nhiều giao dịch trong một câu được lưu **tất cả-hoặc-không**.
- `CAN_XAC_NHAN`: trả `ban_nhap` (cùng hình dạng `POST /giao-dich`, chỗ chưa rõ để `null`) + `ly_do[]` (mã máy đọc được) + `thong_diep` (câu hỏi làm rõ). Client cho người dùng sửa rồi gọi `POST /giao-dich`.
- `XEM_TRUOC` (khi `tu_dong_luu=false`) · `KHONG_PHAI_GIAO_DICH`.

Lý do hỏi lại (`ly_do[].ma`): `AI_SO_TIEN_KHONG_KHOP` (AI đọc số khác với cụm gốc "50k", bắt lỗi sai bậc độ lớn bằng parser xác định `vn_amount`) · `AI_SO_TIEN_LON` (≥ `AI_NGUONG_XAC_NHAN_SO_TIEN`) · `AI_SO_TIEN_BANG_0` · `AI_CHUA_RO_VI` · `AI_CHUA_CO_VI` · `AI_DANH_MUC_GAN_DUNG` · `AI_KHONG_TIM_THAY_DANH_MUC` · `AI_NGAY_KHONG_HOP_LE` · `AI_NGAY_BAT_THUONG`.

### (b) Chat SSE — hợp đồng cho app mobile
```
POST /api/v1/ai/tro-ly/chat      Authorization: Bearer <access_token>
{"noi_dung": "Tháng này tôi tiêu nhiều nhất vào khoản gì?", "ma_phien": null}     # ma_phien null = phiên mới
→ 200 text/event-stream
event: phien       data: {"ma_phien","phien_moi","ma_tin_nhan_nguoi_dung"}   # luôn đầu tiên: lưu ma_phien cho lượt sau
event: trang_thai  data: {"buoc":"tra_cuu","cong_cu":"lay_tong_quan","mo_ta":"Đang tính tổng quan thu chi…"}   # hiện "đang tra cứu"
event: noi_dung    data: {"delta":"Tháng này bạn…"}                           # NỐI các delta lại thành câu trả lời
event: hoan_tat    data: {"ma_phien","ma_tin_nhan","su_dung":{"dau_vao","dau_ra","so_vong"}}   # kết thúc OK
event: loi         data: {"code":"AI_KHONG_KHA_DUNG","thong_diep":"…"}         # kết thúc lỗi (HTTP vẫn 200 vì đã mở stream)
: ping                                                                          # comment mỗi 15s, bỏ qua
```
- `POST` + header Authorization nên **không dùng được `EventSource`** của trình duyệt; React Native dùng `fetch` + `ReadableStream` hoặc `react-native-sse` (hỗ trợ POST/header).
- Lỗi **trước** khi mở stream là JSON thường `{"detail","code"}` với HTTP status: `401` · `404` (phiên không phải của bạn) · `422` · `429` (kèm `Retry-After`) · `503 AI_CHUA_CAU_HINH`.
- Nếu kết nối đứt mà chưa nhận `hoan_tat`/`loi`: phần đã stream **vẫn được lưu**; gọi `GET /ai/tro-ly/phien/{id}` để lấy lại.
- Nginx/ALB: tắt buffering (server đã gửi `X-Accel-Buffering: no`) và đặt idle timeout > 15s.

**Công cụ của trợ lý** (tất cả chỉ ĐỌC, khoá theo người dùng từ JWT): `lay_tong_quan` · `tim_giao_dich` · `xu_huong_thu_chi` · `lay_ngan_sach` · `lay_tai_khoan` · `lay_danh_muc`.
Trợ lý không có công cụ ghi/sửa/xóa nào.

## Cấu hình AI
| Biến | Mặc định | Ghi chú |
|---|---|---|
| `LLM_MODEL` | `anthropic/claude-sonnet-5-5` | Đổi nhà cung cấp: `openai/gpt-4o`, `gemini/...` + khoá tương ứng |
| `LLM_API_KEY` | – | hoặc `ANTHROPIC_API_KEY` trong môi trường |
| `LLM_TEMPERATURE` | *(không gửi)* | Theo LiteLLM, Sonnet 5.5 chỉ chấp nhận mặc định: đặt khác = lỗi cấu hình |
| `LLM_TOOL_CHOICE_BAT_BUOC` | `false` | Theo LiteLLM, Sonnet 5.5 không hỗ trợ ép tool; bật cho model hỗ trợ (vd gpt-4o) |
| `AI_MAX_TOOL_ROUNDS` / `AI_STREAM_DEADLINE_SECONDS` | 6 / 120 | trần số vòng công cụ / thời gian mỗi lượt chat |
| `AI_GIOI_HAN_MOI_PHUT` / `_GIO` | 10 / 100 | rate limit theo người dùng (**theo process**) |
| `AI_HISTORY_MESSAGES` / `_MAX_CHARS` | 20 / 12000 | lịch sử đưa vào ngữ cảnh |

## Đã / chưa kiểm chứng 
**Đã kiểm chứng bằng test tự động:** logic nghiệp vụ AI (208 test); cách ly dữ liệu giữa người dùng ở mọi công cụ; LiteLLMdịch đúng
OpenAI→Anthropic (model, system, tools → `input_schema`, lịch sử tool → `tool_use`/`tool_result`), gom `tool_use` JSON dở dang khi stream,
chuẩn hoá lỗi 401/403/429/400/5xx/timeout; luồng SSE chạy thật từ nhà cung cấp tới client (đo thời điểm đến từng mảnh chữ).
**CHƯA kiểm chứng:** hành vi của **model AI thật** (chất lượng trích xuất tiếng Việt, chọn công cụ, độ chính xác phân tích) và giao thức
Anthropic thật (server giả mô phỏng theo tài liệu). → Chạy `python -m scripts.kiem_tra_llm` với khoá thật, và thử một loạt câu thật
(`"1tr2"`, `"2 củ"`, `"hôm qua"`…).

## Lưu ý vận hành & bảo mật
- **Quyền riêng tư:** dữ liệu tài chính (số dư, giao dịch, ghi chú) được gửi tới nhà cung cấp LLM khi người dùng dùng AI. Cần: điều khoản/đồng ý rõ ràng trong app, rà soát chính sách lưu trữ dữ liệu của nhà cung cấp.
- **Chi phí:** rate limit hiện đếm **trong bộ nhớ từng process** (chạy N worker = N lần hạn mức). Cần Redis hoặc API gateway để giới hạn chính xác toàn cụm. Nên đặt thêm hạn mức chi tiêu ở dashboard nhà cung cấp.
- **Prompt injection:** văn bản người dùng/ghi chú giao dịch là dữ liệu không tin cậy. Hệ thống phòng thủ theo lớp: công cụ chỉ-đọc và khoá theo JWT, schema `extra=forbid`, PostgreSQL READ ONLY cho công cụ, mọi kết quả trích xuất đều bị server kiểm tra lại. Prompt chỉ là lớp thứ yếu.
- **Kết nối DB:** không giữ connection trong lúc chờ LLM (session ngắn quanh từng thao tác) nên nhiều người chat đồng thời không làm cạn pool.
- Lịch sử chat chỉ lưu văn bản (đúng ERD); kết quả công cụ không lưu, mỗi lượt mới tra cứu lại.
