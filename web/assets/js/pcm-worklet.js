/* =========================================================================
 * pcm-worklet.js – AudioWorklet chạy trong luồng âm thanh riêng.
 * Nhiệm vụ: hạ tần số lấy mẫu (48 kHz/44,1 kHz -> 16 kHz) bằng lọc trung bình
 * hộp (box filter), đổi sang PCM 16-bit và gửi về luồng chính theo khối 250 ms.
 * File phải nằm riêng vì AudioWorklet chỉ nạp được module từ URL.
 * ========================================================================= */
class PcmDownsampler extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const opts = (options && options.processorOptions) || {};
    this.targetRate = opts.targetRate || 16000;
    this.ratio = sampleRate / this.targetRate;      // sampleRate là biến toàn cục của AudioWorklet
    this.frameSize = opts.frameSize || 4000;         // 4000 mẫu @16 kHz = 250 ms
    this.out = new Int16Array(this.frameSize);
    this.outIdx = 0;
    this.acc = 0;
    this.accN = 0;
    this.phase = 0;
    this.port.onmessage = (e) => {
      if (e.data === 'flush' && this.outIdx > 0) {
        this.port.postMessage(this.out.slice(0, this.outIdx));
        this.outIdx = 0;
      }
    };
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) return true;
    const ch = input[0];                              // chỉ lấy kênh đầu (mono)
    for (let i = 0; i < ch.length; i++) {
      this.acc += ch[i];
      this.accN += 1;
      this.phase += 1;
      if (this.phase >= this.ratio) {                 // gom đủ ~ratio mẫu -> 1 mẫu đầu ra
        this.phase -= this.ratio;
        let v = this.acc / this.accN;
        this.acc = 0;
        this.accN = 0;
        if (v > 1) v = 1; else if (v < -1) v = -1;
        this.out[this.outIdx++] = v < 0 ? v * 0x8000 : v * 0x7fff;
        if (this.outIdx === this.frameSize) {
          const copy = this.out.slice(0);
          this.port.postMessage(copy, [copy.buffer]);
          this.outIdx = 0;
        }
      }
    }
    return true;
  }
}

registerProcessor('pcm-downsampler', PcmDownsampler);
