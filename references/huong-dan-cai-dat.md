# Hướng dẫn chạy dự án VishGuard

File này chỉ hướng dẫn **cách cài và chạy** dự án trên Windows. Phần giới thiệu và kiến trúc nằm trong [README.md](../README.md) ở thư mục gốc.

Thư mục dự án: `E:\Personal Projects\vishing-detector`. Mọi lệnh và đường dẫn dưới đây tính từ thư mục này.

## Mục lục

- 0. Cần cài sẵn trên máy
- 1. Cài đặt lần đầu
- 2. Chạy mỗi lần dùng
- 3. Dùng thử các chức năng: giám sát cuộc gọi, tổng quan, lịch sử
- 4. Tắt hệ thống
- 5. Các phần tùy chọn: C++, kiểm tra, Whisper nhẹ, PhoBERT, API ngoài, tạo tài khoản
- 6. Chạy bằng lệnh khi file `.bat` báo lỗi
- 7. Kiểm tra đã chạy đúng chưa
- 8. Lỗi thường gặp khi chạy

---

## 0. Cần cài sẵn trên máy (làm một lần)

| Phần mềm | Bắt buộc? | Ghi chú |
|---|---|---|
| **XAMPP** (PHP 8 + MySQL/MariaDB) | Có | Cài ở `C:\xampp`, là đường dẫn mặc định |
| **Python 3.10 – 3.13** | Có | Tải từ python.org. Khi cài nhớ tick **"py launcher"** |
| **Chrome hoặc Edge** | Có | Firefox không hỗ trợ nhận dạng giọng nói Web Speech |
| **Internet** | Lần đầu | Để tải thư viện Python (~1–2 GB) và mô hình Whisper (~480 MB) |
| **Visual Studio Build Tools** (workload "Desktop development with C++") | Không | Chỉ cần khi muốn build module C++ (bước 5.1) |

> ⚠ Trên máy này, lệnh `python` đang trỏ tới bản Python của MSYS2. Mọi file `.bat` đã tự dùng lệnh `py`. Nếu gõ lệnh tay, hãy dùng `py -3.13`, đừng dùng `python`.

---

## 1. Cài đặt lần đầu (chỉ làm một lần)

**Bước 1 – Bật XAMPP**

Mở **XAMPP Control Panel**, bấm **Start** ở dòng **Apache** và **MySQL**, đợi hai dòng chuyển sang màu xanh.

**Bước 2 – Bấm đúp `1_CAI_DAT.bat`**

File này tự làm lần lượt 5 bước:

1. Sinh khóa bí mật dùng chung giữa PHP và Python.
2. Gắn thư mục `web` vào XAMPP (`C:\xampp\htdocs\vishing`) và tạo CSDL `vishing_detector` kèm dữ liệu mẫu.
3. Tạo môi trường Python tại `ai_service\.venv`.
4. Cài thư viện Python. Bước này lâu nhất, khoảng 5–15 phút.
5. Huấn luyện mô hình văn bản baseline, chỉ mất vài giây.

Khi thấy dòng **`CAI DAT XONG!`** là cài xong. Bấm phím bất kỳ để đóng cửa sổ.

- Nếu CSDL đã có từ trước, file sẽ hỏi `Import lai CSDL tu dau [Y,N]?`:
  - **N**: giữ dữ liệu cũ.
  - **Y**: xóa hết và tạo lại từ đầu.
- Nếu MySQL chưa bật, file tự mở XAMPP Control Panel rồi dừng. Bấm Start xong thì bấm đúp lại `1_CAI_DAT.bat`.

**Bước 3 – Đổi mật khẩu tài khoản demo**

Mở PowerShell tại thư mục dự án (trong File Explorer: chuột phải vào chỗ trống, chọn **Open in Terminal**), rồi chạy:

```powershell
C:\xampp\php\php.exe scripts\create_user.php --reset admin
```

Làm tương tự cho `nv01` và `nv02` nếu cần. Mật khẩu mới phải có ít nhất 10 ký tự, gồm chữ hoa, chữ thường và số.

---

## 2. Chạy mỗi lần dùng

1. Mở **XAMPP Control Panel**, **Start** Apache và MySQL.
2. Bấm đúp **`2_CHAY.bat`**. Trình duyệt tự mở trang **http://localhost/vishing/**.
3. Đăng nhập:

   | Tài khoản | Mật khẩu mặc định | Vai trò |
   |---|---|---|
   | `admin` | `Admin@123` | Quản trị, xem toàn hệ thống |
   | `nv01`, `nv02` | `Agent@123` | Nhân viên, chỉ xem cuộc gọi của mình |

4. **Giữ cửa sổ đen của `2_CHAY.bat` mở** trong suốt lúc dùng, vì đó là dịch vụ AI.
   - Lần đầu, dịch vụ phải tải mô hình Whisper nên cần chờ vài phút.
   - Thấy dòng `Application startup complete` là AI đã sẵn sàng.

> Không chạy `2_CHAY.bat` (hoặc tắt nó đi) thì web **vẫn dùng được**, nhưng chỉ chấm điểm bằng **luật từ khóa**. Huy hiệu trên trang sẽ báo "chế độ dự phòng".

---

## 3. Dùng thử các chức năng

### 3.1 Giám sát cuộc gọi (menu "Giám sát cuộc gọi")

1. Tick ô **"Tôi đã thông báo cho khách hàng…"**. Đây là bước bắt buộc, không tick thì không bắt đầu được.
2. Chọn nguồn âm thanh:
   - **Micro**: nói trực tiếp vào micro. Trình duyệt sẽ hỏi quyền micro, bấm **Allow**.
   - **File audio**: chọn một file WAV/MP3 (tối đa 25 MB). File được phát ra loa và phân tích.
3. Chọn có bật **Web Speech API** hay không. Tính năng này hiện chữ ngay khi nói, nhưng gửi âm thanh lên Google/Microsoft, nên **chỉ dùng khi demo**.
4. Bấm **Bắt đầu**, nói hoặc phát file, rồi bấm **Kết thúc**. Cuối cùng chọn **Lừa đảo / Bình thường / Chưa chắc**.

Câu mẫu để nói thử:

| Nói câu này | Kết quả mong đợi |
|---|---|
| "Tôi muốn hỏi lãi suất tiết kiệm sáu tháng" | 🟢 Thấp |
| "Tôi là công an, anh đọc mã OTP cho tôi" | 🟡 Trung bình |
| "Tôi là cán bộ công an, anh đọc mã OTP vừa gửi ngay lập tức" | 🔴 Cao |
| "Ngân hàng không bao giờ yêu cầu chị cung cấp mã OTP" | 🟢 Thấp (câu nhắc an toàn) |

Không có micro thì gõ các câu trên vào ô **"Thử nhanh bằng văn bản"** rồi bấm **Phân tích** (hoặc Ctrl+Enter).

### 3.2 Tổng quan (menu "Tổng quan")

Trang này hiện biểu đồ xu hướng (chọn **30 ngày** hoặc **12 tuần**) và danh sách cảnh báo đang mở. Mỗi cảnh báo có các nút **Đúng lừa đảo / Báo nhầm / Đã xem**.

### 3.3 Lịch sử (menu "Lịch sử")

Lọc cuộc gọi theo mức rủi ro, xác nhận hoặc ngày. Bấm **Chi tiết** để xem từng đoạn 4 giây: lời thoại (đã che số), điểm và lý do.

---

## 4. Tắt hệ thống

1. Ở cửa sổ đen của `2_CHAY.bat`: bấm **Ctrl+C** hoặc đóng cửa sổ.
2. Trong XAMPP Control Panel: bấm **Stop** ở Apache và MySQL.

---

## 5. Các phần tùy chọn

### 5.1 Build module C++ (`3_BUILD_CPP_tuy_chon.bat`)

- **Điều kiện**: phải chạy `1_CAI_DAT.bat` trước và đã cài Visual Studio Build Tools (hoặc MinGW).
- **Khi thành công**: tắt rồi chạy lại `2_CHAY.bat`. Trang http://127.0.0.1:8000/health sẽ báo `"audio":"cpp"`.
- **Khi lỗi**: không sao, hệ thống tự dùng Librosa (`"audio":"librosa"`).
- **Lưu ý**: Windows trên máy này có bật chính sách **Application Control**, có thể chặn file `.pyd` vừa build. Khi đó hệ thống cũng tự chuyển sang Librosa.

### 5.2 Kiểm tra và lấy số liệu (`4_KIEM_TRA.bat`)

File này chạy 20 unit test và đánh giá precision / recall / tỉ lệ báo nhầm trên `data\test_separate`. Kết quả ghi vào **`data\eval_report.md`**.

### 5.3 Máy yếu: dùng Whisper nhẹ hơn

Mở `ai_service\.env` bằng Notepad, sửa `WHISPER_MODEL=small` thành `WHISPER_MODEL=base`, rồi chạy lại `2_CHAY.bat`.

### 5.4 Dùng PhoBERT thay cho mô hình baseline

1. Mở `notebooks\train_text_classifier.ipynb` trên Google Colab (có GPU) và chạy hết các ô.
2. Tải thư mục `phobert-vishing` về, chép vào `ai_service\models\`.
3. Cài thêm thư viện:

   ```powershell
   ai_service\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
   ```

   ```powershell
   ai_service\.venv\Scripts\python.exe -m pip install transformers pyvi
   ```

4. Chạy lại `2_CHAY.bat`. Trang `/health` sẽ báo `"text":"phobert"`.

### 5.5 Tầng API ngoài (mặc định TẮT)

Chỉ bật khi dữ liệu là demo hoặc đã ẩn danh.

1. Cài thư viện:

   ```powershell
   ai_service\.venv\Scripts\python.exe -m pip install anthropic
   ```

2. Trong `ai_service\.env`, đặt:

   ```
   EXTERNAL_API_ENABLED=true
   EXTERNAL_DATA_IS_DEMO_OR_ANONYMIZED=true
   EXTERNAL_API_KEY=<khóa API của bạn>
   ```

3. Chạy lại `2_CHAY.bat`.

### 5.6 Tạo thêm tài khoản

Chạy trong PowerShell tại thư mục dự án:

```powershell
C:\xampp\php\php.exe scripts\create_user.php nv03 "Lê Văn C" agent
```

---

## 6. Chạy bằng lệnh (khi file `.bat` báo lỗi)

Mở PowerShell tại thư mục dự án (MySQL phải đang bật) và chạy lần lượt.

**Cài đặt lần đầu:**

```powershell
py scripts\setup_secrets.py
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_xampp.ps1
```

```powershell
py -3.13 -m venv ai_service\.venv
```

```powershell
ai_service\.venv\Scripts\python.exe -m pip install -r ai_service\requirements.txt
```

```powershell
ai_service\.venv\Scripts\python.exe scripts\train_baseline.py
```

**Mỗi lần chạy AI:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_ai.ps1
```

Muốn import CSDL bằng tay: mở http://localhost/phpmyadmin, import `database\schema.sql` trước rồi đến `database\seed.sql`, chọn charset `utf8mb4`.

---

## 7. Kiểm tra đã chạy đúng chưa

| Kiểm tra | Cách làm | Đúng khi |
|---|---|---|
| Web | Mở http://localhost/vishing/ | Thấy trang đăng nhập VishGuard |
| Dữ liệu mẫu | Đăng nhập `admin`, vào **Tổng quan** | Có biểu đồ với khoảng 110 cuộc gọi mẫu |
| Dịch vụ AI | Mở http://127.0.0.1:8000/health | Thấy `"status":"ok"` |
| Kết nối web ↔ AI | Trang **Giám sát cuộc gọi** | Huy hiệu xanh "AI sẵn sàng…" |
| Dự phòng | Đóng cửa sổ `2_CHAY.bat` trong lúc đang gọi | Huy hiệu chuyển sang "luật từ khóa (dự phòng)", trang vẫn chạy |

---

## 8. Lỗi thường gặp khi chạy

| Hiện tượng | Cách sửa |
|---|---|
| Trang báo "Không kết nối được cơ sở dữ liệu" | MySQL chưa bật, hoặc chưa chạy `1_CAI_DAT.bat` |
| Mở http://localhost/vishing/ báo **Not Found** | Chưa gắn thư mục web. Chạy lại `1_CAI_DAT.bat` và chọn **N** để giữ dữ liệu |
| Apache không Start được | Cổng 80 bị Skype/IIS chiếm. Tắt chương trình đó, hoặc đổi cổng trong XAMPP (khi đó địa chỉ thành `http://localhost:<cổng>/vishing/`) |
| `1_CAI_DAT.bat` lỗi ở bước cài thư viện | Kiểm tra Internet rồi bấm lại. Nếu vẫn lỗi với Python 3.13, cài Python 3.11, xóa thư mục `ai_service\.venv` rồi bấm lại |
| Huy hiệu báo "AI chưa chạy" dù đã mở `2_CHAY.bat` | Lần đầu phải chờ tải Whisper. Chờ tới dòng `Application startup complete` |
| AI báo lỗi `TOKEN_INVALID` | Khóa PHP và Python bị lệch. Chạy `py scripts\setup_secrets.py --force`, rồi tắt và chạy lại `2_CHAY.bat` |
| Không dùng được micro | Phải mở bằng `http://localhost/...` (không mở file trực tiếp), cho phép micro ở biểu tượng ổ khóa trên thanh địa chỉ |
| Web Speech báo lỗi `network` | Tính năng này cần Internet. Có thể tắt nó, Whisper vẫn chép lời |
| Cửa sổ AI hiện cảnh báo `BACKLOG` | Máy xử lý chậm. Làm theo mục 5.3 (dùng `WHISPER_MODEL=base`) hoặc chọn kênh **HTTP** trên trang giám sát |
| Biểu đồ không hiện | Chart.js tải từ Internet, cần có mạng |
| Đăng nhập báo sai dù đúng mật khẩu | Tài khoản bị khóa 15 phút sau 5 lần nhập sai. Chờ 15 phút hoặc đặt lại mật khẩu bằng `create_user.php --reset` |
