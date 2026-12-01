# data/raw – Dữ liệu gốc (KHÔNG commit)

Đặt ở đây các ghi âm hoặc lời thoại gốc **trước khi** ẩn danh. Thư mục đã có trong `.gitignore`.

## Bắt buộc trước khi thu thập

Áp dụng Nghị định 13/2023/NĐ-CP về bảo vệ dữ liệu cá nhân:

- **Có sự đồng ý** bằng văn bản của người được ghi âm, nêu rõ mục đích: nghiên cứu học tập, phòng chống lừa đảo.
- **Không dùng dữ liệu khách hàng thật** của ngân hàng hay tổng đài.
- **Ẩn danh trước khi dùng**:
  - Bỏ tên, số điện thoại, số tài khoản, số thẻ, CCCD, địa chỉ.
  - Có thể dùng `mask_pii()` trong `ai_service/security.py` để che tự động, sau đó kiểm tra lại bằng mắt.
- **Xóa bản gốc** sau khi đã ẩn danh xong hoặc khi kết thúc đề tài.

## Lưu ý cho tầng API ngoài

Chỉ bật `EXTERNAL_API_ENABLED` với dữ liệu demo hoặc đã ẩn danh. Lý do: văn bản sẽ được gửi tới máy chủ của nhà cung cấp mô hình.
