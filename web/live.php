<?php
/**
 * live.php – Màn hình giám sát cuộc gọi theo thời gian thực.
 * Nhân viên bật micro (giả lập cuộc gọi) hoặc chọn file audio; hệ thống
 * vẽ phổ tần số, chép lời, chấm điểm rủi ro và gợi ý cách xử lý.
 */
declare(strict_types=1);

require_once __DIR__ . '/includes/auth.php';

$user = require_login();

$pageTitle = 'Giám sát cuộc gọi';
$activeNav = 'live';
$useChart = true;
// Cấu hình cho JS qua thẻ <meta> (CSP không cho script inline)
$metaConfig = [
    'vd-ai-http' => (string) cfg('ai.http_url'),
    'vd-ai-ws' => (string) cfg('ai.ws_url'),
    'vd-web-speech-default' => cfg('privacy.web_speech_default') ? '1' : '0',
    'vd-segment-seconds' => (string) cfg('ai.segment_seconds'),
];
$pageScripts = [
    'assets/js/rules.js',
    'assets/js/audio.js',
    'assets/js/speech.js',
    'assets/js/ai_client.js',
    'assets/js/charts.js',
    'assets/js/live.js',
];

require __DIR__ . '/includes/header.php';
?>
<div class="privacy-banner" role="note">
  <strong>Quyền riêng tư:</strong> phải thông báo cho khách hàng rằng cuộc gọi được ghi âm và phân tích
  (Nghị định 13/2023/NĐ-CP). Lời thoại được che số điện thoại, số thẻ, CCCD, mã OTP trước khi lưu; hệ thống
  không lưu file âm thanh. <strong>Web Speech API</strong> gửi âm thanh lên máy chủ Google/Microsoft nên
  <strong>chỉ dùng để demo với dữ liệu giả</strong> – khi dùng thật hãy tắt và để Whisper (chạy cục bộ) chép lời.
</div>

<div class="live-grid">
  <section class="card controls" aria-labelledby="h-setup">
    <h2 id="h-setup">1. Thiết lập cuộc gọi</h2>
    <div id="setup-fields">
      <label class="check">
        <input type="checkbox" id="consent">
        <span>Tôi đã thông báo cho khách hàng rằng cuộc gọi được <b>ghi âm và phân tích tự động</b> (bắt buộc).</span>
      </label>

      <div class="field">
        <span class="label">Nguồn âm thanh (giả lập VoIP)</span>
        <div class="radio-row">
          <label><input type="radio" name="source" value="mic" checked> Micro (cuộc gọi trực tiếp)</label>
          <label><input type="radio" name="source" value="file"> File audio (phát lại cuộc gọi)</label>
        </div>
      </div>

      <div class="field" id="file-field" hidden>
        <label for="audio-file">Chọn file audio (WAV/MP3/OGG, tối đa 25 MB)</label>
        <input type="file" id="audio-file" accept="audio/*">
      </div>

      <div class="field">
        <label for="caller">Số gọi đến (tùy chọn)</label>
        <input type="tel" id="caller" maxlength="20" placeholder="Ví dụ 0912 345 678" autocomplete="off">
        <small class="muted">Chỉ lưu dạng băm (HMAC) và số đã che, không lưu số thật.</small>
      </div>

      <label class="switch">
        <input type="checkbox" id="opt-webspeech">
        <span>Dùng Web Speech API để hiện chữ ngay <span class="warn-text">(gửi âm thanh lên Google/Microsoft – chỉ demo)</span></span>
      </label>
      <label class="switch">
        <input type="checkbox" id="opt-ai" checked>
        <span>Gửi tới tầng AI Python chạy cục bộ (Whisper + mô hình văn bản + đặc trưng âm thanh)</span>
      </label>
      <div class="field">
        <label for="opt-transport">Kênh gửi tới AI</label>
        <select id="opt-transport">
          <option value="ws">WebSocket – gửi liên tục (realtime)</option>
          <option value="http">HTTP POST /analyze – gửi từng đoạn</option>
        </select>
      </div>
    </div>

    <div class="btn-row">
      <button type="button" id="btn-start" class="btn btn-primary">Bắt đầu</button>
      <button type="button" id="btn-stop" class="btn" disabled>Kết thúc</button>
    </div>
    <div id="msg" class="msg" role="status" aria-live="polite"></div>
    <div id="save-status" class="muted small"></div>
  </section>

  <section class="card risk-card" aria-labelledby="h-risk">
    <h2 id="h-risk">2. Mức rủi ro</h2>
    <div id="risk-box" class="risk-box level-none" aria-live="polite">
      <div class="risk-score"><span id="risk-score">--</span><small>/100</small></div>
      <div class="risk-level" id="risk-level">Chưa bắt đầu</div>
      <div class="risk-source" id="risk-source">—</div>
    </div>
    <div class="badges">
      <span id="badge-mode" class="badge">Chế độ: —</span>
      <span id="badge-ai" class="badge">AI: đang kiểm tra…</span>
      <span id="badge-speech" class="badge">Web Speech: tắt</span>
      <span id="badge-synth" class="badge badge-danger" hidden>Nghi giọng tổng hợp/bất thường</span>
    </div>
    <div class="sub-scores">
      Luật JS (tạm): <b id="score-rules">0</b> ·
      Văn bản AI: <b id="score-text">–</b> ·
      Âm thanh AI: <b id="score-audio">–</b> ·
      Cao nhất cuộc gọi: <b id="score-max">0</b>
    </div>
    <div id="alert-banner" class="alert-banner" hidden>
      <strong id="alert-title"></strong>
      <ul id="alert-advice"></ul>
    </div>
    <h3>Lý do (giải thích được)</h3>
    <ul id="reasons" class="reasons"><li class="muted">Chưa có dấu hiệu.</li></ul>
  </section>

  <section class="card spectrum-card" aria-labelledby="h-spec">
    <h2 id="h-spec">Phổ tần số (realtime)</h2>
    <canvas id="spectrum" class="spectrum" aria-label="Phổ tần số âm thanh"></canvas>
    <div class="meter" aria-hidden="true"><div id="meter-bar" class="meter-bar"></div></div>
    <div class="muted small" id="audio-info">—</div>
  </section>

  <section class="card transcript-card" aria-labelledby="h-tr">
    <h2 id="h-tr">Lời thoại</h2>
    <h3>Web Speech / nhập tay (trình duyệt)</h3>
    <div id="transcript" class="transcript" aria-live="polite"></div>
    <div id="interim" class="interim"></div>
    <h3>Whisper (AI chạy cục bộ, đã che thông tin cá nhân)</h3>
    <div id="transcript-ai" class="transcript"></div>
  </section>

  <section class="card timeline-card" aria-labelledby="h-tl">
    <h2 id="h-tl">Diễn biến điểm rủi ro</h2>
    <div class="chart-box"><canvas id="timeline"></canvas></div>
    <p class="muted small">Đường liền: điểm cuối (AI thắng khi có). Đường đứt: điểm luật JS tạm thời.</p>
  </section>

  <section class="card test-card" aria-labelledby="h-test">
    <h2 id="h-test">Thử nhanh bằng văn bản</h2>
    <textarea id="test-text" rows="3" maxlength="2000"
      placeholder="Ví dụ: Tôi là cán bộ công an, anh đọc mã OTP vừa gửi cho tôi ngay lập tức"></textarea>
    <div class="btn-row">
      <button type="button" id="btn-test" class="btn">Phân tích (Ctrl+Enter)</button>
      <small class="muted">Đang có cuộc gọi thì câu này được thêm vào lời thoại (nguồn: nhập tay).</small>
    </div>
    <div id="test-result" class="test-result"></div>
  </section>

  <section class="card verdict-card" id="verdict-card" hidden aria-labelledby="h-verdict">
    <h2 id="h-verdict">Kết thúc – nhân viên xác nhận</h2>
    <p>Hệ thống chỉ hỗ trợ. Theo bạn, cuộc gọi vừa rồi là:</p>
    <div class="btn-row">
      <button type="button" class="btn btn-danger" data-verdict="scam">Lừa đảo</button>
      <button type="button" class="btn btn-ok" data-verdict="legit">Bình thường</button>
      <button type="button" class="btn" data-verdict="unknown">Chưa chắc</button>
    </div>
    <div id="verdict-msg" class="msg"></div>
  </section>
</div>
<?php require __DIR__ . '/includes/footer.php'; ?>
