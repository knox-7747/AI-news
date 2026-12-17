# Bot Quét Tin Tuyển Sinh Đại Học (GitHub Actions -> Telegram)

Bot tự động quét RSS từ 7 trang báo giáo dục chính thống mỗi 15 phút, lọc theo từ khóa tuyển sinh ĐH / THPTQG / ĐGNL / ĐGTD, dùng Gemini Flash-Lite tóm tắt ngắn tiếng Việt và gửi tin mới về Telegram.

## 1. Cấu hình GitHub Secrets (Bắt buộc)

Kho nên để **Public** để dùng GitHub Actions miễn phí không giới hạn phút. Tuyệt đối **không** ghi token hay API key vào code; hãy thêm 3 Secrets tại:
**Repository -> Settings -> Secrets and variables -> Actions -> New repository secret**:

- `TELEGRAM_BOT_TOKEN`: Token bot tạo từ `@BotFather`.
- `TELEGRAM_CHAT_ID`: Chat ID nhận tin nhắn.
- `GEMINI_API_KEY`: API key Gemini (dùng model `gemini-3.5-flash-lite`).

## 2. Chạy tay lần đầu

1. Vào tab **Actions** trên GitHub -> chọn workflow **News Bot Tuyển Sinh**.
2. Nhấn **Run workflow** -> **Run workflow**.
3. Lần chạy đầu tiên bot sẽ tạo file `seen.json` chứa các tin hiện có và **không gửi tin nào** (tránh spam tin cũ). Các lần sau chỉ gửi tin mới trong vòng 6 giờ gần nhất.

## 3. Bật lại lịch chạy nếu GitHub tạm tắt

GitHub tự tắt lịch `cron` sau ~60 ngày kho không có commit. Bot đã tự động ghi file `heartbeat.txt` và gửi tin nhắn báo sống mỗi tuần 1 lần để tránh bị tắt. Nếu lịch vẫn bị tắt do repo tạm dừng:
- Vào **Actions** -> chọn **News Bot Tuyển Sinh** -> nhấn nút **Enable workflow** ở thanh thông báo trên cùng.
