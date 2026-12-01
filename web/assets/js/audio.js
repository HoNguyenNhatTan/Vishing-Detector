/* =========================================================================
 * audio.js – Thu âm thanh (micro hoặc file), vẽ phổ tần số realtime bằng
 * Web Audio API, và lấy PCM 16 kHz mono để gửi cho tầng AI Python.
 *
 * Giả lập VoIP: micro = cuộc gọi đang diễn ra; file audio = phát lại một
 * cuộc gọi đã ghi (file vẫn được phát ra loa để nhân viên nghe).
 * ========================================================================= */
(function (global) {
  'use strict';

  const TARGET_RATE = 16000;     // tần số mẫu backend cần
  const FRAME_SIZE = 4000;       // 250 ms mỗi khối PCM gửi về luồng chính

  function noop() {}

  /* ---------------------------- AudioEngine ---------------------------- */
  class AudioEngine {
    constructor(opts) {
      opts = opts || {};
      this.onPcm = opts.onPcm || noop;       // nhận Int16Array (16 kHz)
      this.onEnded = opts.onEnded || noop;   // file phát xong
      this._reset();
    }

    _reset() {
      this.ctx = null;
      this.analyser = null;
      this.sink = null;
      this.stream = null;
      this.mediaEl = null;
      this.source = null;
      this.capture = null;
      this.captureKind = null;
      this.objectUrl = null;
      this.kind = null;
    }

    async _initContext() {
      const Ctx = global.AudioContext || global.webkitAudioContext;
      if (!Ctx) throw new Error('Trình duyệt không hỗ trợ Web Audio API.');
      this.ctx = new Ctx();
      if (this.ctx.state === 'suspended') await this.ctx.resume();

      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 2048;
      this.analyser.smoothingTimeConstant = 0.75;
      this.analyser.minDecibels = -95;
      this.analyser.maxDecibels = -20;

      // Nút "câm" để kéo dữ liệu qua bộ thu PCM mà không phát ra loa
      this.sink = this.ctx.createGain();
      this.sink.gain.value = 0;
      this.sink.connect(this.ctx.destination);
    }

    /** Gắn bộ thu PCM: ưu tiên AudioWorklet, lỗi thì dùng ScriptProcessor (cũ). */
    async _initCapture(node) {
      try {
        await this.ctx.audioWorklet.addModule('assets/js/pcm-worklet.js');
        const w = new AudioWorkletNode(this.ctx, 'pcm-downsampler', {
          numberOfInputs: 1,
          numberOfOutputs: 1,
          outputChannelCount: [1],
          processorOptions: { targetRate: TARGET_RATE, frameSize: FRAME_SIZE }
        });
        w.port.onmessage = (e) => this.onPcm(e.data);
        node.connect(w);
        w.connect(this.sink);
        this.capture = w;
        this.captureKind = 'worklet';
      } catch (err) {
        console.warn('AudioWorklet không dùng được, chuyển sang ScriptProcessor:', err);
        const sp = this.ctx.createScriptProcessor(4096, 1, 1);
        const ratio = this.ctx.sampleRate / TARGET_RATE;
        let acc = 0, accN = 0, phase = 0, idx = 0;
        let out = new Int16Array(FRAME_SIZE);
        sp.onaudioprocess = (ev) => {
          const ch = ev.inputBuffer.getChannelData(0);
          for (let i = 0; i < ch.length; i++) {
            acc += ch[i]; accN += 1; phase += 1;
            if (phase >= ratio) {
              phase -= ratio;
              let v = acc / accN; acc = 0; accN = 0;
              if (v > 1) v = 1; else if (v < -1) v = -1;
              out[idx++] = v < 0 ? v * 0x8000 : v * 0x7fff;
              if (idx === FRAME_SIZE) { this.onPcm(out); out = new Int16Array(FRAME_SIZE); idx = 0; }
            }
          }
        };
        node.connect(sp);
        sp.connect(this.sink);
        this.capture = sp;
        this.captureKind = 'scriptprocessor';
      }
    }

    async startMic() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error('Không truy cập được micro. Hãy dùng Chrome/Edge và mở trang qua http://localhost.');
      }
      // Tắt khử ồn/tự chỉnh âm lượng để giữ nguyên đặc trưng giọng nói cho phân tích
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: false, autoGainControl: false }
      });
      await this._initContext();
      this.source = this.ctx.createMediaStreamSource(this.stream);
      this.source.connect(this.analyser);          // KHÔNG nối ra loa để tránh hú
      await this._initCapture(this.source);
      this.kind = 'mic';
    }

    async startFile(file) {
      await this._initContext();
      this.objectUrl = URL.createObjectURL(file);
      this.mediaEl = new Audio();
      this.mediaEl.src = this.objectUrl;
      this.mediaEl.preload = 'auto';
      this.mediaEl.addEventListener('ended', () => this.onEnded());
      this.source = this.ctx.createMediaElementSource(this.mediaEl);
      this.source.connect(this.analyser);
      this.analyser.connect(this.ctx.destination);  // phát ra loa để nhân viên nghe
      await this._initCapture(this.source);
      await this.mediaEl.play();
      this.kind = 'file';
    }

    get sampleRate() { return this.ctx ? this.ctx.sampleRate : 0; }

    /** Dừng mọi thứ; chờ worklet đẩy nốt phần PCM còn trong bộ đệm. */
    async stop() {
      if (this.capture && this.captureKind === 'worklet') {
        try { this.capture.port.postMessage('flush'); } catch (e) { /* bỏ qua */ }
        await new Promise((r) => setTimeout(r, 120));
      }
      try { if (this.mediaEl) this.mediaEl.pause(); } catch (e) { /* bỏ qua */ }
      if (this.stream) this.stream.getTracks().forEach((t) => t.stop());
      if (this.capture) {
        try { this.capture.disconnect(); } catch (e) { /* bỏ qua */ }
        if (this.captureKind === 'worklet') this.capture.port.onmessage = null;
        else this.capture.onaudioprocess = null;
      }
      try { if (this.source) this.source.disconnect(); } catch (e) { /* bỏ qua */ }
      if (this.ctx) { try { await this.ctx.close(); } catch (e) { /* bỏ qua */ } }
      if (this.objectUrl) URL.revokeObjectURL(this.objectUrl);
      this._reset();
    }
  }

  /* ---------------------------- SpectrumView --------------------------- */
  class SpectrumView {
    constructor(canvas, meterEl) {
      this.canvas = canvas;
      this.g = canvas.getContext('2d');
      this.meter = meterEl || null;
      this.analyser = null;
      this.sampleRate = 48000;
      this.raf = 0;
      this.freq = null;
      this.time = null;
      this.bars = 64;
      this.drawIdle();
    }

    attach(analyser, sampleRate) {
      this.analyser = analyser;
      this.sampleRate = sampleRate || 48000;
      this.freq = new Uint8Array(analyser.frequencyBinCount);
      this.time = new Float32Array(analyser.fftSize);
    }

    start() {
      const loop = () => { this._draw(); this.raf = requestAnimationFrame(loop); };
      cancelAnimationFrame(this.raf);
      this.raf = requestAnimationFrame(loop);
    }

    stop() {
      cancelAnimationFrame(this.raf);
      this.raf = 0;
      this.analyser = null;
      if (this.meter) this.meter.style.width = '0%';
      this.drawIdle();
    }

    _resize() {
      const dpr = global.devicePixelRatio || 1;
      const w = this.canvas.clientWidth || 600;
      const h = this.canvas.clientHeight || 200;
      if (this.canvas.width !== Math.round(w * dpr) || this.canvas.height !== Math.round(h * dpr)) {
        this.canvas.width = Math.round(w * dpr);
        this.canvas.height = Math.round(h * dpr);
      }
      this.g.setTransform(dpr, 0, 0, dpr, 0, 0);
      return { w: w, h: h };
    }

    drawIdle() {
      const s = this._resize();
      this.g.clearRect(0, 0, s.w, s.h);
      this.g.fillStyle = getComputedStyle(this.canvas).color || '#888';
      this.g.font = '13px system-ui, sans-serif';
      this.g.textAlign = 'center';
      this.g.fillText('Phổ tần số sẽ hiện khi bắt đầu cuộc gọi', s.w / 2, s.h / 2);
    }

    _draw() {
      if (!this.analyser) return;
      const s = this._resize();
      const g = this.g;
      const labelH = 16;
      const plotH = s.h - labelH;
      this.analyser.getByteFrequencyData(this.freq);
      g.clearRect(0, 0, s.w, s.h);

      // Trục tần số dạng log từ 60 Hz đến 8 kHz (dải tiếng nói)
      const nyq = this.sampleRate / 2;
      const fMin = 60;
      const fMax = Math.min(8000, nyq);
      const binHz = nyq / this.freq.length;
      const logMin = Math.log10(fMin), logMax = Math.log10(fMax);
      const gap = 2;
      const barW = (s.w - gap * (this.bars - 1)) / this.bars;

      for (let b = 0; b < this.bars; b++) {
        const f0 = Math.pow(10, logMin + (logMax - logMin) * (b / this.bars));
        const f1 = Math.pow(10, logMin + (logMax - logMin) * ((b + 1) / this.bars));
        let lo = Math.floor(f0 / binHz), hi = Math.max(lo, Math.ceil(f1 / binHz));
        hi = Math.min(hi, this.freq.length - 1);
        let v = 0;
        for (let i = lo; i <= hi; i++) if (this.freq[i] > v) v = this.freq[i];
        const ratio = v / 255;
        const bh = Math.max(1, ratio * plotH);
        g.fillStyle = 'hsl(' + Math.round(140 - 140 * ratio) + ', 70%, 45%)';
        g.fillRect(b * (barW + gap), plotH - bh, barW, bh);
      }

      // Nhãn tần số
      g.fillStyle = getComputedStyle(this.canvas).color || '#888';
      g.font = '11px system-ui, sans-serif';
      g.textAlign = 'center';
      [100, 250, 500, 1000, 2000, 4000, 8000].forEach(function (f) {
        if (f < fMin || f > fMax) return;
        const x = ((Math.log10(f) - logMin) / (logMax - logMin)) * s.w;
        g.fillText(f >= 1000 ? (f / 1000) + 'k' : String(f), Math.min(Math.max(x, 12), s.w - 12), s.h - 3);
      });

      // Thanh mức âm lượng (RMS -> dBFS)
      if (this.meter) {
        this.analyser.getFloatTimeDomainData(this.time);
        let sum = 0;
        for (let i = 0; i < this.time.length; i++) sum += this.time[i] * this.time[i];
        const rms = Math.sqrt(sum / this.time.length);
        const db = 20 * Math.log10(rms + 1e-9);
        const pct = Math.max(0, Math.min(100, ((db + 70) / 70) * 100));
        this.meter.style.width = pct.toFixed(0) + '%';
      }
    }
  }

  /* --------------------------- Tiện ích PCM/WAV ------------------------ */
  function concatInt16(chunks) {
    let total = 0;
    chunks.forEach(function (c) { total += c.length; });
    const out = new Int16Array(total);
    let off = 0;
    chunks.forEach(function (c) { out.set(c, off); off += c.length; });
    return out;
  }

  /** Đóng gói PCM16 mono thành file WAV (44 byte header) để gửi /analyze. */
  function encodeWav(samples, sampleRate) {
    sampleRate = sampleRate || TARGET_RATE;
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const v = new DataView(buffer);
    function str(off, s) { for (let i = 0; i < s.length; i++) v.setUint8(off + i, s.charCodeAt(i)); }
    str(0, 'RIFF');
    v.setUint32(4, 36 + samples.length * 2, true);
    str(8, 'WAVE');
    str(12, 'fmt ');
    v.setUint32(16, 16, true);          // kích thước khối fmt
    v.setUint16(20, 1, true);           // PCM
    v.setUint16(22, 1, true);           // mono
    v.setUint32(24, sampleRate, true);
    v.setUint32(28, sampleRate * 2, true);
    v.setUint16(32, 2, true);
    v.setUint16(34, 16, true);
    str(36, 'data');
    v.setUint32(40, samples.length * 2, true);
    for (let i = 0; i < samples.length; i++) v.setInt16(44 + i * 2, samples[i], true);
    return new Blob([buffer], { type: 'audio/wav' });
  }

  global.VDAudio = {
    AudioEngine: AudioEngine,
    SpectrumView: SpectrumView,
    encodeWav: encodeWav,
    concatInt16: concatInt16,
    TARGET_RATE: TARGET_RATE
  };
})(window);
