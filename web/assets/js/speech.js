/* =========================================================================
 * speech.js – Nhận dạng giọng nói tiếng Việt bằng Web Speech API (vi-VN).
 *
 * ⚠ QUYỀN RIÊNG TƯ: Web Speech API của Chrome gửi âm thanh lên máy chủ
 * Google (Edge gửi lên Microsoft) để nhận dạng. Vì vậy CHỈ dùng khi demo với
 * dữ liệu giả. Khi chạy thật hãy tắt công tắc "Web Speech" và để tầng AI
 * Python (faster-whisper chạy cục bộ) chép lời.
 * Ngoài ra Web Speech chỉ nghe được MICRO, không nghe được file audio.
 * ========================================================================= */
(function (global) {
  'use strict';

  const Recognition = global.SpeechRecognition || global.webkitSpeechRecognition || null;

  class SpeechTranscriber {
    constructor(opts) {
      opts = opts || {};
      this.lang = opts.lang || 'vi-VN';
      this.onInterim = opts.onInterim || function () {};
      this.onFinal = opts.onFinal || function () {};
      this.onStatus = opts.onStatus || function () {};
      this.rec = null;
      this.active = false;
      this.fatal = false;
      this.networkRetries = 0;
    }

    static isSupported() { return Recognition !== null; }

    start() {
      if (!Recognition) {
        this.onStatus('unsupported', 'Trình duyệt không hỗ trợ Web Speech API (hãy dùng Chrome hoặc Edge).');
        return false;
      }
      this.active = true;
      this.fatal = false;
      this.networkRetries = 0;
      this._create();
      this._safeStart();
      return true;
    }

    stop() {
      this.active = false;
      if (this.rec) {
        try { this.rec.stop(); } catch (e) { /* bỏ qua */ }
      }
      this.onStatus('stopped', 'Đã dừng nhận dạng giọng nói.');
    }

    _create() {
      const rec = new Recognition();
      rec.lang = this.lang;
      rec.continuous = true;          // nghe liên tục
      rec.interimResults = true;      // trả chữ tạm trong lúc nói
      rec.maxAlternatives = 1;

      rec.onstart = () => this.onStatus('listening', 'Đang nghe (Web Speech vi-VN)…');

      rec.onresult = (event) => {
        let interim = '';
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const res = event.results[i];
          const text = (res[0] && res[0].transcript ? res[0].transcript : '').trim();
          if (!text) continue;
          if (res.isFinal) this.onFinal(text);
          else interim += (interim ? ' ' : '') + text;
        }
        this.onInterim(interim);
        this.networkRetries = 0;
      };

      rec.onerror = (event) => {
        const err = event.error;
        if (err === 'no-speech' || err === 'aborted') return;        // bình thường, tự khởi động lại
        if (err === 'not-allowed' || err === 'service-not-allowed') {
          this.fatal = true;
          this.onStatus('error', 'Không có quyền dùng micro cho nhận dạng giọng nói.');
        } else if (err === 'network') {
          this.networkRetries += 1;
          this.onStatus('error', 'Lỗi mạng khi gửi âm thanh tới dịch vụ nhận dạng (lần ' + this.networkRetries + ').');
          if (this.networkRetries > 5) this.fatal = true;
        } else if (err === 'language-not-supported') {
          this.fatal = true;
          this.onStatus('error', 'Trình duyệt không hỗ trợ nhận dạng tiếng Việt.');
        } else {
          this.onStatus('error', 'Lỗi nhận dạng: ' + err);
        }
      };

      // Chrome tự dừng sau một lúc im lặng -> khởi động lại nếu vẫn đang chạy
      rec.onend = () => {
        if (this.active && !this.fatal) {
          setTimeout(() => { if (this.active) this._safeStart(); }, this.networkRetries ? 1500 : 250);
        } else if (this.fatal) {
          this.active = false;
          this.onStatus('stopped', 'Nhận dạng giọng nói đã dừng.');
        }
      };

      this.rec = rec;
    }

    _safeStart() {
      try { this.rec.start(); } catch (e) { /* đã chạy rồi thì bỏ qua */ }
    }
  }

  global.VDSpeech = { SpeechTranscriber: SpeechTranscriber };
})(window);
