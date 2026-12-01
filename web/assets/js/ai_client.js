/* =========================================================================
 * ai_client.js – Giao tiếp với tầng AI Python (FastAPI).
 *
 * Luồng bảo mật: trình duyệt KHÔNG giữ khóa bí mật. Mỗi lần cần gọi Python,
 * trình duyệt xin PHP (api/token.php) một token ngắn hạn (5 phút) gắn với
 * đúng call_uuid. Python tự kiểm tra chữ ký token bằng khóa dùng chung với PHP.
 * ========================================================================= */
(function (global) {
  'use strict';

  class StreamSession {
    constructor(ws) {
      this.ws = ws;
      this.info = null;
      this.closed = false;
      this.stopping = false;
      this.lastError = null;
    }

    get isOpen() { return !this.closed && this.ws.readyState === WebSocket.OPEN; }

    /** Gửi khối PCM16 (Int16Array). Bỏ qua nếu mạng nghẽn quá nhiều. */
    sendPcm(int16) {
      if (!this.isOpen || this.stopping) return false;
      if (this.ws.bufferedAmount > 2000000) return false;
      this.ws.send(int16);                    // gửi đúng phần dữ liệu của view
      return true;
    }

    /** Gửi gợi ý chữ (từ Web Speech) cho đoạn seq_no. */
    sendText(seqNo, text) {
      if (!this.isOpen || !text) return;
      this.ws.send(JSON.stringify({ type: 'text', seq_no: seqNo, text: String(text).slice(0, 2000) }));
    }

    /** Báo kết thúc: server xử lý nốt phần âm thanh còn lại rồi gửi call_summary. */
    stop() {
      if (!this.isOpen) return;
      this.stopping = true;
      this.ws.send(JSON.stringify({ type: 'stop' }));
    }

    close() {
      try { this.ws.close(1000, 'client-close'); } catch (e) { /* bỏ qua */ }
      this.closed = true;
    }
  }

  class AIClient {
    constructor(opts) {
      this.csrf = opts.csrf;
      this.tokenUrl = opts.tokenUrl || 'api/token.php';
      this.httpBase = (opts.httpBase || 'http://127.0.0.1:8000').replace(/\/+$/, '');
      this.wsUrl = opts.wsUrl || 'ws://127.0.0.1:8000/ws/stream';
      this.tok = null;
      this.tokCall = null;
      this.tokExp = 0;
    }

    /** Kiểm tra Python còn sống không (không cần token). Trả null nếu lỗi. */
    async health(timeoutMs) {
      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), timeoutMs || 2500);
      try {
        const r = await fetch(this.httpBase + '/health', { signal: ctrl.signal, cache: 'no-store' });
        if (!r.ok) return null;
        return await r.json();
      } catch (e) {
        return null;
      } finally {
        clearTimeout(t);
      }
    }

    /** Xin token từ PHP; dùng lại token cũ nếu còn hạn > 60 giây. */
    async getToken(callUuid, force) {
      const now = Date.now() / 1000;
      if (!force && this.tok && this.tokCall === callUuid && this.tokExp - now > 60) return this.tok;
      const r = await fetch(this.tokenUrl, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': this.csrf },
        body: JSON.stringify({ call_uuid: callUuid })
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok || !data.ok) {
        const err = new Error(data.error || ('Không lấy được token (HTTP ' + r.status + ')'));
        err.status = r.status;
        throw err;
      }
      this.tok = data.token;
      this.tokCall = callUuid;
      this.tokExp = now + (data.expires_in || 300);
      if (data.ai_http) this.httpBase = String(data.ai_http).replace(/\/+$/, '');
      if (data.ai_ws) this.wsUrl = data.ai_ws;
      return this.tok;
    }

    /** POST /analyze: gửi một đoạn WAV (và/hoặc chữ) và nhận điểm. */
    async analyze(opts) {
      const token = await this.getToken(opts.callUuid);
      const fd = new FormData();
      fd.append('call_uuid', opts.callUuid);
      fd.append('seq_no', String(opts.seqNo));
      if (opts.text) fd.append('text', String(opts.text).slice(0, 2000));
      if (opts.textSource) fd.append('text_source', opts.textSource);
      if (opts.wavBlob) fd.append('audio', opts.wavBlob, 'segment.wav');

      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), 30000);
      try {
        const r = await fetch(this.httpBase + '/analyze', {
          method: 'POST',
          headers: { 'Authorization': 'Bearer ' + token },
          body: fd,
          signal: ctrl.signal
        });
        const data = await r.json().catch(() => ({}));
        if (r.status === 401) this.tok = null;          // token hết hạn -> lần sau xin lại
        if (!r.ok) {
          const e = new Error((data.error && data.error.message) || ('AI service lỗi HTTP ' + r.status));
          e.status = r.status;
          throw e;
        }
        return data;
      } finally {
        clearTimeout(t);
      }
    }

    /**
     * Mở WebSocket /ws/stream. Tin nhắn đầu tiên mang token (không đặt token
     * trên URL để tránh bị ghi vào log). Resolve khi server trả "ready".
     */
    async openStream(opts) {
      const token = await this.getToken(opts.callUuid, true);
      return new Promise((resolve, reject) => {
        let ws;
        try { ws = new WebSocket(this.wsUrl); } catch (e) { reject(e); return; }
        ws.binaryType = 'arraybuffer';
        const session = new StreamSession(ws);
        let ready = false;
        const timer = setTimeout(() => {
          if (!ready) {
            try { ws.close(); } catch (e) { /* bỏ qua */ }
            reject(new Error('Hết thời gian chờ AI service mở WebSocket.'));
          }
        }, 10000);

        ws.onopen = () => {
          ws.send(JSON.stringify({
            type: 'start', token: token, call_uuid: opts.callUuid,
            sample_rate: 16000, encoding: 'pcm_s16le', channels: 1,
            start_seq: opts.startSeq || 0
          }));
        };

        ws.onmessage = (ev) => {
          if (typeof ev.data !== 'string') return;
          let msg;
          try { msg = JSON.parse(ev.data); } catch (e) { return; }
          switch (msg.type) {
            case 'ready':
              ready = true;
              clearTimeout(timer);
              session.info = msg;
              resolve(session);
              if (opts.onReady) opts.onReady(msg);
              break;
            case 'score':
              if (opts.onScore) opts.onScore(msg);
              break;
            case 'call_summary':
              if (opts.onSummary) opts.onSummary(msg);
              break;
            case 'warning':
            case 'error':
              session.lastError = msg;
              if (opts.onWarning) opts.onWarning(msg);
              break;
            default:
              break;
          }
        };

        ws.onerror = () => { /* chi tiết lỗi sẽ có ở onclose */ };

        ws.onclose = (ev) => {
          clearTimeout(timer);
          session.closed = true;
          if (!ready) {
            const extra = session.lastError ? ': ' + session.lastError.message : '';
            reject(new Error('AI service đóng kết nối (mã ' + ev.code + ')' + extra));
          } else if (opts.onClose) {
            opts.onClose(ev, session);
          }
        };
      });
    }
  }

  global.VDAIClient = { AIClient: AIClient };
})(window);
