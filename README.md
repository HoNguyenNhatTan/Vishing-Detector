# VishGuard – Công cụ phát hiện tấn công lừa đảo qua giọng nói (vishing)

Hệ thống **hỗ trợ nhân viên** ngân hàng và trung tâm cuộc gọi nhận diện các nỗ lực tấn công kỹ thuật xã hội qua điện thoại. Hệ thống không thay thế nhân viên.

- **Phân tích theo thời gian thực**: âm thanh (phổ tần số, đặc trưng giọng) và lời thoại (Whisper + mô hình văn bản + bộ luật).
- **Đầu ra**: điểm rủi ro 0–100 với 3 mức 🟢 thấp / 🟡 trung bình / 🔴 cao, kèm **lý do giải thích được** và **gợi ý xử lý**.
- **Phạm vi**: chỉ phục vụ mục đích PHÒNG THỦ. Quyết định cuối cùng luôn thuộc về con người.

> Đây là đồ án học tập. Dữ liệu huấn luyện là dữ liệu **tổng hợp**, xem mục [Dữ liệu và đánh giá](#dữ-liệu-và-đánh-giá).

---

## ▶ Chạy nhanh: chỉ cần bấm đúp file

Trước khi bấm bất kỳ file nào: mở **XAMPP Control Panel**, bấm **Start** ở dòng **Apache** và **MySQL**, đợi chữ chuyển xanh.

| Thứ tự | Bấm đúp file | Khi nào | Làm gì |
|---|---|---|---|
| 1 | `1_CAI_DAT.bat` | **Một lần duy nhất** | Sinh khóa bí mật, gắn web vào XAMPP, import CSDL, tạo môi trường Python, cài thư viện (~1–2 GB, cần Internet), huấn luyện mô hình baseline |
| 2 | `2_CHAY.bat` | **Mỗi lần dùng** | Kiểm tra Apache/MySQL, mở http://localhost/vishing/, chạy dịch vụ AI. **Giữ cửa sổ đen mở**; đóng nó thì tắt AI và web tự chuyển sang chế độ luật từ khóa |
| 3 | `3_BUILD_CPP_tuy_chon.bat` | Tùy chọn | Build module C++ `audio_core`. Lỗi cũng không sao, hệ thống tự dùng Librosa |
| 4 | `4_KIEM_TRA.bat` | Khi cần số liệu | Chạy unit test và đánh giá precision/recall, ghi vào `data/eval_report.md` |

Đăng nhập bằng `admin` / `Admin@123` rồi đổi mật khẩu ngay (xem bước 2 ở phần cài đặt chi tiết). Phần dưới đây là cách làm bằng lệnh, dùng khi một file `.bat` báo lỗi.

---

## Kiến trúc

```
Trình duyệt (Chrome/Edge)                         PHP 8 + MySQL (XAMPP)
┌─────────────────────────────────────┐          ┌────────────────────────────────┐
│ audio.js  : micro/file → phổ tần số │  token   │ api/token.php   cấp JWT 5 phút │
│            → PCM 16 kHz             │◄────────►│ api/save_call.php lưu cuộc gọi │
│ speech.js : Web Speech vi-VN → chữ  │  lưu     │ api/stats.php   xu hướng       │
│ rules.js  : luật từ khóa → điểm TẠM │          │ api/alerts.php  cảnh báo       │
│ live.js   : điều phối, AI THẮNG     │          │ đăng nhập, phân quyền, audit   │
└───────────────┬─────────────────────┘          └────────────────────────────────┘
                │ WS /ws/stream hoặc POST /analyze (Bearer token)
                ▼
Python FastAPI (127.0.0.1:8000)
┌──────────────────────────────────────────────────────────────────────────────┐
│ stt.py (faster-whisper, CPU)  text_classifier.py (PhoBERT → TF-IDF → luật)   │
│ audio_features.py: C++ audio_core ──lỗi──► Librosa ──lỗi──► NumPy            │
│ fusion.py: gộp điểm, chống báo nhầm, hysteresis   external_api.py (TẮT)      │
└──────────────────────────────────────────────────────────────────────────────┘
```

**Quy tắc kiến trúc đã cài đặt:**

1. Kết quả AI Python luôn thắng. Điểm của luật JS chỉ hiển thị tạm (`live.js` → `updateDisplay`).
2. Python sập thì web tự chuyển sang **chế độ luật từ khóa** và thử kết nối lại sau mỗi 15 giây.
3. C++ lỗi hoặc không build được thì tự dùng **Librosa**. Không có Librosa thì dùng **NumPy** (`audio_features.AudioAnalyzer`), kể cả khi C++ lỗi giữa chừng lúc đang chạy.
4. Ưu tiên giảm báo nhầm:
   - Lên mức cao cần 2 đoạn liên tiếp ≥ 70 hoặc ≥ 2 nhóm dấu hiệu.
   - Chỉ riêng âm thanh thì tối đa mức trung bình.
   - Có nhóm "lời khuyên an toàn" để trừ điểm.
   - Hạ mức từ từ (hysteresis).
5. Mô hình được nạp một lần trong `lifespan`. Âm thanh xử lý theo đoạn 4 giây.
6. Giả lập VoIP bằng micro hoặc file audio.

---

## Cấu trúc thư mục

```
vishing-detector/
├── 1_CAI_DAT.bat 2_CHAY.bat 3_BUILD_CPP_tuy_chon.bat 4_KIEM_TRA.bat   # bấm đúp để chạy
├── web/                         # chạy dưới XAMPP (junction C:\xampp\htdocs\vishing)
│   ├── index.php login.php logout.php dashboard.php live.php history.php .htaccess
│   ├── api/        token.php save_call.php stats.php alerts.php
│   ├── includes/   config.php db.php auth.php helpers.php header.php footer.php .htaccess
│   └── assets/     css/style.css · data/scam_patterns.json (bộ luật dùng chung JS + Python)
│                   js/ audio.js speech.js rules.js live.js charts.js ai_client.js dashboard.js pcm-worklet.js
├── database/       schema.sql seed.sql
├── ai_service/     main.py stt.py text_classifier.py audio_features.py fusion.py config.py
│                   security.py rules_engine.py external_api.py .env.example
│                   requirements.txt requirements-optional.txt models/ tests/test_core.py
├── cpp_audio/      CMakeLists.txt build.ps1 include/audio_core.h
│                   src/ vad.cpp features.cpp mfcc.cpp bindings.cpp
│                   tests/ selftest.cpp test_audio_core.py
├── data/           raw/ synthetic/ test_separate/
├── notebooks/      train_text_classifier.ipynb
├── scripts/        setup_secrets.py setup_xampp.ps1 run_ai.ps1 gen_seed.py gen_synthetic.py
│                   train_baseline.py evaluate.py create_user.php analyze_transcript.py
├── references/     huong-dan-cai-dat.md bao-cao.md demo.md
└── SKILL.md        # khai báo folder này là skill của Claude Code
```

---

## Cài đặt và chạy trên Windows

### 0. Cần có

| Thành phần | Ghi chú |
|---|---|
| XAMPP (PHP 8.x, MariaDB) | Mặc định ở `C:\xampp` |
| Python 3.10 – 3.13 | Dùng lệnh `py` (Python Launcher). ⚠ Trên máy này lệnh `python` đang trỏ tới **MSYS2** (`C:\msys64\...`), đừng dùng nó để tạo venv. |
| Chrome hoặc Edge | Firefox không có Web Speech API |
| (Tùy chọn, GĐ4) Visual Studio Build Tools, workload "Desktop development with C++" | Hoặc MinGW của MSYS2. CMake được cài qua pip. |

Các lệnh dưới đây chạy trong PowerShell, tại thư mục gốc dự án.

### 1. Sinh khóa bí mật dùng chung PHP ↔ Python

```powershell
py scripts\setup_secrets.py
```

Lệnh này tạo `web/includes/config.local.php` và `ai_service/.env` với cùng một `AI_SHARED_SECRET`. Cả hai file đều đã nằm trong `.gitignore`.

### 2. Web + CSDL 

1. Mở **XAMPP Control Panel**, bấm **Start** cho Apache và MySQL.
2. Tạo junction tới `htdocs` và import CSDL (schema + dữ liệu mẫu):

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup_xampp.ps1
   ```

   Muốn làm tay: vào phpMyAdmin, import `database/schema.sql` rồi `database/seed.sql`; sau đó copy hoặc junction thư mục `web` thành `C:\xampp\htdocs\vishing`.
3. Mở **http://localhost/vishing/** và đăng nhập bằng tài khoản demo:

   | Tài khoản | Mật khẩu | Vai trò |
   |---|---|---|
   | `admin` | `Admin@123` | admin |
   | `nv01`, `nv02` | `Agent@123` | nhân viên |

4. **Đổi mật khẩu ngay**:

   ```powershell
   C:\xampp\php\php.exe scripts\create_user.php --reset admin
   ```

Đến đây web đã chạy được ở **chế độ luật từ khóa**: vào *Giám sát cuộc gọi*, tick ô thông báo ghi âm, rồi bấm *Bắt đầu*.

### 3. Dịch vụ AI Python 

```powershell
py -3.13 -m venv ai_service\.venv
ai_service\.venv\Scripts\python.exe -m pip install --upgrade pip
ai_service\.venv\Scripts\python.exe -m pip install -r ai_service\requirements.txt
ai_service\.venv\Scripts\python.exe scripts\train_baseline.py
powershell -ExecutionPolicy Bypass -File scripts\run_ai.ps1
```

- Lệnh thứ 4 huấn luyện mô hình TF-IDF + Logistic Regression, mất vài giây.
- Lệnh thứ 5 khởi động dịch vụ ở http://127.0.0.1:8000.
- Lần chạy đầu, Whisper `small` (~480 MB) tự tải về. Máy yếu thì đặt `WHISPER_MODEL=base` trong `ai_service/.env`.
- Kiểm tra: mở http://127.0.0.1:8000/health, sẽ thấy `"status":"ok"` và tên các backend.

### 4. C++ `audio_core` 

```powershell
powershell -ExecutionPolicy Bypass -File cpp_audio\build.ps1
ai_service\.venv\Scripts\python.exe cpp_audio\tests\test_audio_core.py
```

- Script tự cài `pybind11`, `cmake`, `ninja` vào venv và tự chọn MSVC (ưu tiên) hoặc MinGW. Build xong, file `.pyd` được chép vào `ai_service/`.
- Lệnh thứ 2 so sánh với NumPy/Librosa và đo tốc độ.
- Khởi động lại AI service, `/health` sẽ báo `"audio":"cpp"`.
- Build lỗi thì hệ thống vẫn chạy với `"audio":"librosa"`.

> ⚠ Máy phát triển có bật **Windows Application Control / Smart App Control**: chính sách này đã chặn chạy file `.exe` C++ mới biên dịch. Nhiều khả năng nó cũng chặn nạp file `.pyd` chưa ký. Khi đó dịch vụ AI tự chuyển sang Librosa, đúng quy tắc số 3. Để demo C++, hãy build trên máy không bật chính sách này. Không nên tắt tính năng bảo mật chỉ để demo.

### 5. PhoBERT (tùy chọn)

Mở `notebooks/train_text_classifier.ipynb` trên Google Colab (GPU), chạy hết các ô, rồi chép thư mục `phobert-vishing/` vào `ai_service/models/`. Cài thêm thư viện:

```powershell
ai_service\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
ai_service\.venv\Scripts\python.exe -m pip install transformers pyvi
```

### 6. Đánh giá 

```powershell
ai_service\.venv\Scripts\python.exe scripts\evaluate.py
```

Kết quả ghi vào `data/eval_report.md`. Có âm thanh kiểm thử thì thêm `--audio data\test_separate\audio_manifest.csv`.

### 7. Tầng API ngoài (tùy chọn, MẶC ĐỊNH TẮT)

Chỉ bật khi dữ liệu là demo hoặc đã ẩn danh. Cách bật:

1. `pip install anthropic`
2. Trong `ai_service/.env`, đặt:

   ```
   EXTERNAL_API_ENABLED=true
   EXTERNAL_DATA_IS_DEMO_OR_ANONYMIZED=true
   EXTERNAL_API_KEY=<khóa API>
   ```

Cách tầng này hoạt động:

- **Chỉ gửi văn bản đã che PII**, không gửi âm thanh, và chỉ khi điểm cục bộ ≥ 30.
- **Mô hình mặc định** là `claude-opus-5-5`, có bật *server-side fallback* (mô hình chính từ chối thì API tự chạy lại trên mô hình dự phòng).
- **Lỗi hoặc quá giờ thì bỏ qua**, hệ thống vẫn chạy bằng kết quả cục bộ.
- **Khóa API chỉ nằm ở server Python**, không bao giờ xuống trình duyệt.

---

## Kiểm tra chạy đúng

| Bước | Cách kiểm tra | Kết quả mong đợi |
|---|---|---|
| Luật JS | Trang live, ô "Thử nhanh": *Tôi là cán bộ công an, anh đọc mã OTP vừa gửi ngay lập tức* | 75/100, **Cao**, 3 lý do |
| Chống báo nhầm | *Ngân hàng không bao giờ yêu cầu chị cung cấp mã OTP* | **Thấp** |
| Micro + phổ | Bắt đầu cuộc gọi bằng micro và nói | Cột phổ nhảy, chữ hiện ra (nếu bật Web Speech) |
| Python sập | Tắt cửa sổ `run_ai.ps1` khi đang gọi | Huy hiệu "Chế độ: luật từ khóa (dự phòng)", trang vẫn chạy |
| Python sống lại | Chạy lại `run_ai.ps1` | Sau ≤ 15 giây chuyển về "AI Python", điểm AI ghi đè điểm luật |
| Lưu dữ liệu | Kết thúc cuộc gọi → chọn xác nhận | Có trong *Lịch sử*; dashboard cập nhật |
| Unit test lõi | `py -m unittest discover -s ai_service/tests -v` | 20 bài OK (không cần cài thư viện) |

## Lỗi thường gặp

| Triệu chứng | Nguyên nhân / cách sửa |
|---|---|
| Trang trắng hoặc "Không kết nối được cơ sở dữ liệu" | MySQL chưa Start, hoặc chưa import `schema.sql`. Kiểm tra lại user/mật khẩu DB trong `config.php` (hoặc `config.local.php`). |
| "Chưa cấu hình AI_SHARED_SECRET" | Chưa chạy `py scripts\setup_secrets.py`. |
| AI báo `TOKEN_INVALID` | Khóa ở `config.local.php` và `.env` khác nhau. Chạy `py scripts\setup_secrets.py --force` rồi khởi động lại AI. |
| Lỗi CORS / WebSocket đóng mã 4403 | Mở web bằng địa chỉ khác `http://localhost` (ví dụ IP LAN). Thêm origin đó vào `ALLOWED_ORIGINS` trong `.env`. |
| Không xin được quyền micro | Phải mở qua `http://localhost` (secure context), không mở file trực tiếp. Cho phép micro ở biểu tượng ổ khóa. |
| Web Speech báo lỗi `network` | Web Speech cần Internet (gửi âm thanh lên Google/Microsoft). Tắt nó đi để dùng Whisper. |
| Whisper trả câu "Hãy subscribe cho kênh…" | Whisper bịa chữ trên đoạn im lặng. Đã lọc sẵn; nếu còn gặp, thêm cụm từ đó vào `_HALLUCINATIONS` trong `stt.py`. |
| Cảnh báo `BACKLOG` | CPU chậm hơn thời gian thực. Dùng `WHISPER_MODEL=base` hoặc kênh HTTP. |
| `pip install` lỗi trên Python 3.13 | Một số gói chưa có wheel. Cài Python 3.11 rồi dùng `py -3.11 -m venv ...`. |
| Biểu đồ không hiện | Chart.js tải từ CDN `cdn.jsdelivr.net` nên cần Internet. |
| Tiếng Việt lỗi font khi import SQL thủ công | Thêm `--default-character-set=utf8mb4`; trong phpMyAdmin chọn charset `utf8mb4`. |

---

## Hợp đồng API (tóm tắt)

**Python (cần `Authorization: Bearer <token từ token.php>`):**

| Endpoint | Đầu vào | Đầu ra |
|---|---|---|
| `GET /health` | – | `status`, `engines{stt,text,audio}`, `external_api` |
| `POST /analyze` | multipart: `audio` (WAV PCM16 mono 16 kHz, ≤ 6 giây, ≤ 1 MB) và/hoặc `text` (≤ 2000 ký tự), `call_uuid`, `seq_no`, `text_source` | `text_score, audio_score, final_score, level, reasons[], is_synthetic_suspected, transcript, engine, latency_ms…` |
| `WS /ws/stream` | Tin đầu `{"type":"start","token","call_uuid","sample_rate":16000,"encoding":"pcm_s16le","start_seq"}`, sau đó các khung nhị phân PCM16, `{"type":"text",...}`, `{"type":"stop"}` | `ready`, `score` (từng đoạn), `warning`, `call_summary`; mã đóng 4401/4403/4413/4429 |

**PHP (cần đăng nhập + header `X-CSRF-Token` cho POST):**

| Endpoint | Chức năng |
|---|---|
| `POST api/token.php` | Cấp JWT HS256 5 phút, gắn `call_uuid` |
| `POST api/save_call.php` | Lưu cuộc gọi, các đoạn và cảnh báo (upsert, gọi nhiều lần được) |
| `GET api/stats.php?range=day\|week` | Xu hướng, tổng, top kịch bản, tỉ lệ báo nhầm |
| `GET/POST api/alerts.php` | Xem và xử lý cảnh báo (xác nhận / báo nhầm / đã xem) |

---

## Bảo mật và quyền riêng tư

**Phía PHP:**

- **Truy vấn và mật khẩu**: PDO prepared statements thật (`EMULATE_PREPARES=false`), `password_hash`/`password_verify`.
- **Đăng nhập**: khóa tạm 15 phút sau 5 lần sai, thông báo lỗi chung chung, so sánh với hash giả để thời gian phản hồi như nhau.
- **Session**: `HttpOnly`, `SameSite=Strict`, `session_regenerate_id`, tự hết hạn khi không hoạt động.
- **CSRF**: token CSRF ở mọi POST, kèm kiểm tra `Origin`; đăng xuất bằng POST.
- **XSS**: escape mọi đầu ra (`e()`); CSP không có `unsafe-inline`; JS chỉ dùng `textContent`, riêng phần highlight thì escape trước rồi mới bọc thẻ.
- **Kiểm tra đầu vào**: giới hạn kích thước body, số đoạn, độ dài transcript.

**Phía Python:**

- Chỉ nghe ở `127.0.0.1`, CORS chỉ cho origin của web.
- Kiểm tra `Origin` của WebSocket.
- JWT kiểm tra chữ ký (HS256 only), hạn dùng, scope và đúng `call_uuid`.
- Giới hạn kích thước upload và khung WebSocket.

**Quyền riêng tư (Nghị định 13/2023/NĐ-CP):**

- Bắt buộc xác nhận đã thông báo ghi âm thì mới bật micro và lưu dữ liệu.
- Lời thoại được che PII ở cả Python lẫn PHP (SĐT, số thẻ, CCCD, OTP, email, dãy số đọc bằng chữ).
- Không lưu file âm thanh.
- Số gọi đến chỉ lưu HMAC-SHA256 kèm pepper và số đã che.
- Có nhật ký kiểm toán.

**Web Speech API gửi âm thanh lên máy chủ Google (Chrome) hoặc Microsoft (Edge).** Chỉ dùng khi demo với dữ liệu giả. Khi dùng thật, đặt `privacy.web_speech_default=false` và chỉ dùng Whisper chạy cục bộ.

---

## Dữ liệu và đánh giá

- **Dữ liệu huấn luyện là dữ liệu tổng hợp**: `data/synthetic/text_dataset.csv` gồm 1.200 câu, sinh từ 40 kịch bản (`scripts/gen_synthetic.py`). Dữ liệu này khác xa cuộc gọi thật. Giọng TTS cũng khác giọng người.
- **Chia train/val theo kịch bản** (`template_id`) để không rò rỉ.
- **Tập kiểm thử khác nguồn**: `data/test_separate/test_text.csv`. Tập này vẫn do nhóm soạn và chỉ có 40 mẫu, cần bổ sung ghi âm nhập vai.
- **Kết quả hiện tại**: chỉ dùng bộ luật trên tập kiểm thử riêng thì **precision 75%, recall 15%, báo nhầm 5%** (`data/eval_report.md`). Bộ luật rất cứng nhắc, vì vậy mới cần mô hình học máy.
- **Đừng thêm từ khóa bằng cách nhìn vào tập test.** Làm vậy là rò rỉ dữ liệu.
- **F1 ≥ 97% là "quá đẹp"**: các script đều tự cảnh báo khi gặp kết quả như vậy.

Hướng dẫn viết báo cáo: [references/bao-cao.md](references/bao-cao.md). Kịch bản demo: [references/demo.md](references/demo.md).
