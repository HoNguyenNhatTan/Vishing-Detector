/* =========================================================================
 * live.js – Điều phối màn hình giám sát cuộc gọi (live.php).
 *
 * Luồng chính:
 *   âm thanh (micro/file) -> phổ tần số + PCM 16 kHz
 *   Web Speech -> chữ -> rules.js -> điểm TẠM (hiện ngay)
 *   PCM + chữ -> tầng AI Python (WebSocket hoặc HTTP) -> điểm AI (THẮNG)
 *   mỗi 20 giây + khi kết thúc -> api/save_call.php (lưu MySQL)
 * Python sập -> tự chuyển "chế độ luật từ khóa", 15 giây thử kết nối lại.
 * ========================================================================= */
(function () {
  'use strict';

  /* ------------------------------ Cấu hình ----------------------------- */
  const $ = (id) => document.getElementById(id);
  const meta = (name, def) => {
    const m = document.querySelector('meta[name="' + name + '"]');
    return m ? m.content : def;
  };

  const CFG = {
    csrf: meta('csrf-token', ''),
    aiHttp: meta('vd-ai-http', 'http://127.0.0.1:8000'),
    aiWs: meta('vd-ai-ws', 'ws://127.0.0.1:8000/ws/stream'),
    webSpeechDefault: meta('vd-web-speech-default', '1') === '1',
    segSeconds: Math.min(5, Math.max(3, parseFloat(meta('vd-segment-seconds', '4')) || 4)),
    maxFileMb: 25,
    contextSeconds: 60,      // luật JS xét lời thoại trong 60 giây gần nhất
    saveEveryMs: 20000,
    aiRetryMs: 15000,
    aiFreshMs: 20000         // kết quả AI cũ hơn mức này coi như hết hiệu lực
  };
  const RATE = 16000;
  const SEG_SAMPLES = Math.round(CFG.segSeconds * RATE);
  const LEVEL_RANK = { low: 0, medium: 1, high: 2 };
  const LEVEL_LABELS = { low: 'Thấp', medium: 'Trung bình', high: 'Cao' };

  const ai = new VDAIClient.AIClient({ csrf: CFG.csrf, httpBase: CFG.aiHttp, wsUrl: CFG.aiWs });
  const spectrum = new VDAudio.SpectrumView($('spectrum'), $('meter-bar'));
  const timeline = VDCharts.createTimeline($('timeline'));
  const rulesReady = VDRules.load('assets/data/scam_patterns.json').catch((err) => {
    showMsg('Lỗi tải bộ luật: ' + err.message, 'error');
  });

  let S = null;          // trạng thái cuộc gọi hiện tại
  let audio = null;
  let speech = null;

  /* ------------------------------ Tiện ích ------------------------------ */
  function uuidv4() {
    if (window.crypto && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
    const b = new Uint8Array(16);
    crypto.getRandomValues(b);
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
    return h.slice(0, 8) + '-' + h.slice(8, 12) + '-' + h.slice(12, 16) + '-' + h.slice(16, 20) + '-' + h.slice(20);
  }

  function pad2(n) { return String(n).padStart(2, '0'); }

  /** Ngày giờ ISO kèm múi giờ địa phương, ví dụ 2026-12-01T09:30:00+07:00 */
  function toLocalIso(d) {
    const off = -d.getTimezoneOffset();
    const sign = off >= 0 ? '+' : '-';
    const a = Math.abs(off);
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + 'T' +
      pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds()) +
      sign + pad2(Math.floor(a / 60)) + ':' + pad2(a % 60);
  }

  function fmtTime(ms) {
    const s = Math.floor(ms / 1000);
    return pad2(Math.floor(s / 60)) + ':' + pad2(s % 60);
  }

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function showMsg(text, type) {
    const el = $('msg');
    el.textContent = text;
    el.className = 'msg ' + (type ? 'msg-' + type : '');
  }

  function clearMsg() { showMsg('', ''); }

  function setBadge(id, text, cls) {
    const el = $(id);
    el.textContent = text;
    el.className = 'badge' + (cls ? ' badge-' + cls : '');
  }

  function sourceChoice() {
    const r = document.querySelector('input[name="source"]:checked');
    return r ? r.value : 'mic';
  }

  /* ------------------------------ Trạng thái --------------------------- */
  function newState() {
    return {
      running: false,
      stopping: false,
      callUuid: uuidv4(),
      callId: null,
      startedAt: new Date(),
      endedAt: null,
      source: 'mic',
      caller: '',
      useAI: true,
      transport: 'ws',
      useSpeech: false,
      samples: 0,             // tổng số mẫu 16 kHz đã nhận
      seq: 0,                 // số thứ tự đoạn hiện tại
      segPcm: [],             // PCM của đoạn hiện tại (dùng cho chế độ HTTP)
      finals: [],             // lời thoại đã chốt: {t, seq, text, source}
      interim: '',
      segments: new Map(),    // seq -> đoạn
      dirty: new Set(),       // các đoạn chưa lưu
      aiMode: false,
      everAI: false,
      aiConnecting: false,
      lastAI: null,
      lastAIAt: 0,
      stream: null,
      streamFromSeq: 0,
      pending: 0,             // số request HTTP /analyze đang chờ
      timers: [],
      maxScore: 0,
      maxLevel: 'low',
      verdict: 'unknown',
      saving: false,
      saved: false,
      summaryWait: null
    };
  }

  function setMode(aiOn) {
    if (!S) return;
    S.aiMode = aiOn;
    if (aiOn) setBadge('badge-mode', 'Chế độ: AI Python (ưu tiên)', 'ok');
    else setBadge('badge-mode', 'Chế độ: luật từ khóa (dự phòng)', 'warn');
    updateDisplay();
  }

  function setControls(mode) {
    const running = mode === true || mode === 'stopping';
    $('btn-start').disabled = running;
    $('btn-stop').disabled = mode !== true;
    $('btn-stop').textContent = mode === 'stopping' ? 'Đang kết thúc…' : 'Kết thúc';
    document.querySelectorAll('#setup-fields input, #setup-fields select').forEach((el) => { el.disabled = running; });
  }

  function resetUI() {
    $('transcript').innerHTML = '';
    $('transcript-ai').innerHTML = '';
    $('interim').textContent = '';
    $('reasons').innerHTML = '<li class="muted">Chưa có dấu hiệu.</li>';
    $('alert-banner').hidden = true;
    $('verdict-card').hidden = true;
    $('verdict-msg').textContent = '';
    $('save-status').textContent = '';
    $('score-rules').textContent = '0';
    $('score-text').textContent = '–';
    $('score-audio').textContent = '–';
    $('score-max').textContent = '0';
    $('badge-synth').hidden = true;
    timeline.reset();
    renderRisk(null, null, 'Đang khởi động…');
  }

  /* ------------------------------ Bắt đầu ------------------------------ */
  async function startCall() {
    if (S && (S.running || S.stopping)) return;
    clearMsg();
    if (!$('consent').checked) {
      showMsg('Bạn phải xác nhận đã thông báo ghi âm/phân tích cho khách hàng trước khi bắt đầu.', 'error');
      $('consent').focus();
      return;
    }
    await rulesReady;
    if (!VDRules.isLoaded()) {
      showMsg('Chưa tải được bộ luật – kiểm tra file assets/data/scam_patterns.json.', 'error');
      return;
    }

    const source = sourceChoice();
    let file = null;
    if (source === 'file') {
      file = $('audio-file').files[0];
      if (!file) { showMsg('Hãy chọn một file audio.', 'error'); return; }
      if (file.size > CFG.maxFileMb * 1024 * 1024) { showMsg('File quá lớn (tối đa ' + CFG.maxFileMb + ' MB).', 'error'); return; }
      if (file.type && file.type.indexOf('audio/') !== 0) { showMsg('File được chọn không phải âm thanh.', 'error'); return; }
    }
    const caller = $('caller').value.trim();
    if (caller && !/^\+?[0-9 .-]{6,20}$/.test(caller)) {
      showMsg('Số gọi đến không hợp lệ (chỉ gồm số, dấu cách, dấu chấm, gạch ngang).', 'error');
      return;
    }

    S = newState();
    S.source = source;
    S.caller = caller;
    S.useAI = $('opt-ai').checked;
    S.transport = $('opt-transport').value === 'http' ? 'http' : 'ws';
    S.useSpeech = $('opt-webspeech').checked && source === 'mic';
    resetUI();
    setControls(true);

    audio = new VDAudio.AudioEngine({
      onPcm: onPcm,
      onEnded: () => { showMsg('File đã phát xong – tự động kết thúc cuộc gọi.', 'info'); stopCall(); }
    });
    try {
      if (source === 'mic') await audio.startMic();
      else await audio.startFile(file);
    } catch (err) {
      showMsg('Không bắt đầu được âm thanh: ' + err.message, 'error');
      try { await audio.stop(); } catch (e) { /* bỏ qua */ }
      audio = null;
      S = null;
      setControls(false);
      renderRisk(null, null, 'Chưa bắt đầu');
      return;
    }

    S.running = true;
    S.startedAt = new Date();
    spectrum.attach(audio.analyser, audio.sampleRate);
    spectrum.start();
    $('audio-info').textContent = 'Nguồn: ' + (source === 'mic' ? 'micro' : 'file "' + file.name + '"') +
      ' · ' + audio.sampleRate + ' Hz → gửi AI 16 kHz · mỗi đoạn ' + CFG.segSeconds + ' giây · bộ thu: ' + audio.captureKind;

    if (S.useSpeech) {
      startSpeech();
    } else {
      setBadge('badge-speech', source === 'file' ? 'Web Speech: không nghe được file' : 'Web Speech: tắt', '');
      if (source === 'file' && $('opt-webspeech').checked) {
        showMsg('Lưu ý: Web Speech chỉ nghe micro; với file audio, lời thoại do Whisper (AI) chép.', 'info');
      }
    }

    setMode(false);
    if (S.useAI) connectAI();
    else setBadge('badge-ai', 'AI: tắt bởi người dùng', '');

    S.timers.push(setInterval(() => saveCall(false), CFG.saveEveryMs));
    S.timers.push(setInterval(tickAI, CFG.aiRetryMs));
    updateDisplay();
  }

  /* ------------------------------ Tầng AI ------------------------------ */
  function tickAI() {
    if (S && S.running && S.useAI && !S.aiMode && !S.aiConnecting) connectAI();
  }

  async function connectAI() {
    const st = S;
    if (!st || !st.running || st.aiConnecting) return;
    st.aiConnecting = true;
    setBadge('badge-ai', 'AI: đang kết nối…', '');
    try {
      const h = await ai.health();
      if (!h || h.status !== 'ok') throw new Error('AI service không phản hồi tại ' + ai.httpBase);
      if (st !== S || !st.running) return;
      const eng = h.engines || {};
      setBadge('badge-ai', 'AI: STT ' + eng.stt + ' · văn bản ' + eng.text + ' · âm thanh ' + eng.audio, 'ok');

      if (st.transport === 'ws') {
        const fromSeq = st.samples === 0 ? 0 : st.seq + 1;   // kết nối giữa chừng: bắt đầu từ đoạn kế tiếp
        const session = await ai.openStream({
          callUuid: st.callUuid,
          startSeq: fromSeq,
          onScore: onAIResult,
          onSummary: onSummary,
          onWarning: (m) => showMsg('AI: ' + (m.message || m.code), m.type === 'error' ? 'error' : 'info'),
          onClose: onStreamClose
        });
        if (st !== S || !st.running) { session.close(); return; }
        st.stream = session;
        st.streamFromSeq = fromSeq;
      } else {
        await ai.getToken(st.callUuid);
      }
      setMode(true);
    } catch (err) {
      console.warn('Kết nối AI thất bại:', err);
      if (st === S) {
        setMode(false);
        setBadge('badge-ai', 'AI: không khả dụng – tự thử lại sau 15 giây', 'warn');
        if (err.status === 401) showMsg('Phiên đăng nhập đã hết hạn, hãy đăng nhập lại.', 'error');
      }
    } finally {
      st.aiConnecting = false;
    }
  }

  function onStreamClose(ev, session) {
    if (!S || S.stream !== session) return;
    S.stream = null;
    if (S.summaryWait) { S.summaryWait(); S.summaryWait = null; }
    if (!S.stopping) {
      setMode(false);
      setBadge('badge-ai', 'AI: mất kết nối (mã ' + ev.code + ') – dùng luật, sẽ thử lại', 'warn');
    }
  }

  function onSummary(msg) {
    if (!S) return;
    showMsg('AI tổng kết: ' + msg.segments + ' đoạn, điểm cao nhất ' + msg.max_score +
      ', mức cao nhất ' + (LEVEL_LABELS[msg.max_level] || msg.max_level) + '.', 'info');
    if (S.summaryWait) { S.summaryWait(); S.summaryWait = null; }
  }

  async function sendHttpSegment(seq, pcm, text) {
    const st = S;
    st.pending += 1;
    try {
      const res = await ai.analyze({
        callUuid: st.callUuid,
        seqNo: seq,
        wavBlob: VDAudio.encodeWav(pcm, RATE),
        text: text,
        textSource: st.useSpeech ? 'webspeech' : 'manual'
      });
      if (st === S) onAIResult(res);
    } catch (err) {
      console.warn('Gửi /analyze lỗi:', err);
      if (st === S && err.status !== 401 && err.status !== 400) {
        setMode(false);
        setBadge('badge-ai', 'AI: lỗi khi phân tích – dùng luật, sẽ thử lại', 'warn');
      }
    } finally {
      st.pending -= 1;
    }
  }

  function compactReasons(list) {
    return (list || []).slice(0, 10).map((r) => ({
      code: String(r.code || '').slice(0, 50),
      source: r.source || 'rules',
      detail: String(r.detail || r.name || '').slice(0, 200)
    }));
  }

  function touch(seg) { seg._v = (seg._v || 0) + 1; S.dirty.add(seg.seq_no); }

  function trackMax(seg) {
    if (seg.final_score > S.maxScore) S.maxScore = seg.final_score;
    if (LEVEL_RANK[seg.level] > LEVEL_RANK[S.maxLevel]) S.maxLevel = seg.level;
  }

  /** Kết quả AI cho một đoạn – GHI ĐÈ điểm luật của đoạn đó. */
  function onAIResult(r) {
    if (!S || (r.call_uuid && r.call_uuid !== S.callUuid)) return;
    const seq = Number(r.seq_no);
    let seg = S.segments.get(seq);
    if (!seg) {
      seg = {
        seq_no: seq,
        start_ms: r.start_ms != null ? r.start_ms : Math.round(seq * CFG.segSeconds * 1000),
        end_ms: r.end_ms != null ? r.end_ms : Math.round((seq + 1) * CFG.segSeconds * 1000),
        transcript: '', text_source: 'whisper', rule_score: 0
      };
      S.segments.set(seq, seg);
    }
    seg._ai = true;
    if (r.transcript) seg.transcript = r.transcript;
    if (r.text_source) seg.text_source = r.text_source;
    seg.text_score = r.text_score;
    seg.audio_score = r.audio_score;
    seg.final_score = r.final_score;
    seg.level = r.level;
    seg.is_synthetic_suspected = !!r.is_synthetic_suspected;
    seg.reasons = compactReasons(r.reasons);
    touch(seg);

    S.lastAI = r;
    S.lastAIAt = Date.now();
    S.everAI = true;
    if (!S.aiMode && S.running) setMode(true);

    if (r.transcript && r.text_source === 'whisper') appendAITranscript(seg, r.transcript);
    timeline.upsert(seq, fmtTime(seg.start_ms), seg.final_score, seg.rule_score, seg.level);
    trackMax(seg);
    updateDisplay();
  }

  /* ------------------------------ Âm thanh ----------------------------- */
  function onPcm(chunk) {
    if (!S || !S.running) return;
    const start = S.samples;
    const end = start + chunk.length;

    // 1) WebSocket: chỉ gửi phần thuộc các đoạn từ streamFromSeq trở đi
    if (S.stream && S.stream.isOpen) {
      const from = S.streamFromSeq * SEG_SAMPLES;
      if (end > from) S.stream.sendPcm(start >= from ? chunk : chunk.subarray(from - start));
    }

    // 2) Cắt thành các đoạn SEG_SAMPLES mẫu
    let off = 0;
    while (off < chunk.length) {
      const segEnd = (S.seq + 1) * SEG_SAMPLES;
      const take = Math.min(chunk.length - off, segEnd - (start + off));
      S.segPcm.push(chunk.subarray(off, off + take));
      off += take;
      if (start + off >= segEnd) {
        S.samples = start + off;
        closeSegment(S.seq, false);
        S.seq += 1;
        S.segPcm = [];
      }
    }
    S.samples = end;
  }

  function windowText(extra) {
    const since = Date.now() - CFG.contextSeconds * 1000;
    const parts = S.finals.filter((f) => f.t >= since).map((f) => f.text);
    if (extra) parts.push(extra);
    return parts.join('. ');
  }

  /** Chốt một đoạn: chấm điểm luật, vẽ timeline, (HTTP) gửi AI. */
  function closeSegment(seq, partial) {
    const startMs = Math.round(seq * CFG.segSeconds * 1000);
    const endMs = partial ? Math.round((S.samples / RATE) * 1000) : Math.round((seq + 1) * CFG.segSeconds * 1000);
    const lines = S.finals.filter((f) => f.seq === seq);
    const segText = lines.map((f) => f.text).join(' ');
    const rule = VDRules.analyze(windowText(''));

    let seg = S.segments.get(seq);
    if (!seg) {
      seg = {
        seq_no: seq, start_ms: startMs, end_ms: endMs,
        transcript: segText,
        text_source: lines.some((f) => f.source === 'webspeech') ? 'webspeech' : 'manual',
        rule_score: rule.score, text_score: null, audio_score: null,
        final_score: rule.score, level: rule.level,
        is_synthetic_suspected: false, reasons: compactReasons(rule.reasons)
      };
      S.segments.set(seq, seg);
    } else {
      // AI đã trả kết quả trước -> chỉ bổ sung điểm luật, không ghi đè điểm AI
      seg.rule_score = rule.score;
      seg.end_ms = endMs;
      if (!seg.transcript) seg.transcript = segText;
    }
    touch(seg);
    timeline.upsert(seq, fmtTime(startMs), seg.final_score, rule.score, seg.level);
    trackMax(seg);

    if (S.useAI && S.aiMode && S.transport === 'http') {
      const pcm = VDAudio.concatInt16(S.segPcm);
      if (pcm.length >= RATE) sendHttpSegment(seq, pcm, segText);   // bỏ đoạn < 1 giây
    }
    updateDisplay();
  }

  /* ---------------------------- Web Speech ----------------------------- */
  function startSpeech() {
    speech = new VDSpeech.SpeechTranscriber({
      lang: 'vi-VN',
      onInterim: (t) => {
        if (!S) return;
        S.interim = t;
        $('interim').textContent = t;
        updateDisplay();
      },
      onFinal: (t) => addFinal(t, 'webspeech'),
      onStatus: (state, msg) => {
        const label = state === 'listening' ? 'đang nghe' : state === 'error' ? 'lỗi' : state === 'unsupported' ? 'không hỗ trợ' : 'dừng';
        setBadge('badge-speech', 'Web Speech: ' + label, state === 'listening' ? 'ok' : state === 'error' || state === 'unsupported' ? 'warn' : '');
        if (state === 'error' || state === 'unsupported') showMsg(msg, 'error');
      }
    });
    if (!speech.start() && S) S.useSpeech = false;
  }

  function addFinal(text, source) {
    if (!S) return;
    const item = { t: Date.now(), seq: S.seq, text: String(text).slice(0, 2000), source: source };
    S.finals.push(item);
    if (S.finals.length > 600) S.finals.shift();
    S.interim = '';
    $('interim').textContent = '';
    appendTranscript(item);
    if (S.stream && S.stream.isOpen) S.stream.sendText(item.seq, item.text);
    updateDisplay();
  }

  /* ------------------------------ Hiển thị ----------------------------- */
  function appendTranscript(item) {
    const res = VDRules.analyze(item.text);
    const div = document.createElement('div');
    div.className = 'line';
    const meta1 = document.createElement('span');
    meta1.className = 'line-meta';
    meta1.textContent = fmtTime(item.t - S.startedAt.getTime()) + (item.source === 'manual' ? ' · nhập tay' : '');
    const body = document.createElement('span');
    body.innerHTML = VDRules.highlight(item.text, res.highlights);   // highlight() đã escape HTML
    div.appendChild(meta1);
    div.appendChild(body);
    $('transcript').appendChild(div);
    $('transcript').scrollTop = $('transcript').scrollHeight;
  }

  function appendAITranscript(seg, text) {
    const res = VDRules.analyze(text);
    const div = document.createElement('div');
    div.className = 'line level-line-' + seg.level;
    const meta1 = document.createElement('span');
    meta1.className = 'line-meta';
    meta1.textContent = fmtTime(seg.start_ms) + ' · đoạn #' + seg.seq_no;
    const body = document.createElement('span');
    body.innerHTML = VDRules.highlight(text, res.highlights);
    div.appendChild(meta1);
    div.appendChild(body);
    $('transcript-ai').appendChild(div);
    $('transcript-ai').scrollTop = $('transcript-ai').scrollHeight;
  }

  function renderRisk(score, level, sourceLabel) {
    const box = $('risk-box');
    box.className = 'risk-box ' + (level ? 'level-' + level : 'level-none');
    $('risk-score').textContent = score == null ? '--' : String(score);
    $('risk-level').textContent = level ? 'Mức rủi ro: ' + LEVEL_LABELS[level] : 'Chưa có dữ liệu';
    $('risk-source').textContent = sourceLabel || '';
  }

  function renderReasons(reasons) {
    const ul = $('reasons');
    ul.innerHTML = '';
    const list = (reasons || []).filter((r) => r && (r.detail || r.name));
    if (!list.length) {
      const li = document.createElement('li');
      li.className = 'muted';
      li.textContent = 'Chưa có dấu hiệu.';
      ul.appendChild(li);
      return;
    }
    list.slice(0, 8).forEach((r) => {
      const li = document.createElement('li');
      const tag = document.createElement('span');
      tag.className = 'tag tag-' + (r.source || 'rules');
      tag.textContent = r.source === 'audio' ? 'âm thanh' : r.source === 'text' ? 'văn bản AI' : r.source === 'fusion' ? 'tổng hợp' : r.source === 'external' ? 'API ngoài' : 'luật';
      li.appendChild(tag);
      li.appendChild(document.createTextNode(' ' + (r.detail || r.name)));
      ul.appendChild(li);
    });
  }

  function renderAlert(level, reasons) {
    const banner = $('alert-banner');
    if (level !== 'high' && level !== 'medium') { banner.hidden = true; return; }
    banner.hidden = false;
    banner.className = 'alert-banner alert-' + level;
    $('alert-title').textContent = level === 'high'
      ? 'CẢNH BÁO CAO: nhiều dấu hiệu lừa đảo kỹ thuật xã hội. Gợi ý cho bạn:'
      : 'Cần chú ý: có dấu hiệu bất thường. Gợi ý cho bạn:';
    const advice = [];
    (reasons || []).forEach((r) => {
      const p = VDRules.getPattern(r.code);
      if (p && p.advice && advice.indexOf(p.advice) === -1) advice.push(p.advice);
    });
    if (level === 'high') advice.push('Tạm dừng mọi thao tác theo yêu cầu của người gọi và báo giám sát viên.');
    advice.push('Hệ thống chỉ hỗ trợ – quyết định cuối cùng là của bạn.');
    const ul = $('alert-advice');
    ul.innerHTML = '';
    advice.slice(0, 5).forEach((a) => {
      const li = document.createElement('li');
      li.textContent = a;
      ul.appendChild(li);
    });
  }

  /** Quyết định hiển thị: kết quả AI (còn mới) THẮNG; không có thì dùng luật JS. */
  function updateDisplay() {
    if (!S) return;
    const rule = VDRules.analyze(windowText(S.interim));
    $('score-rules').textContent = String(rule.score);

    const aiFresh = S.lastAI && (Date.now() - S.lastAIAt) < CFG.aiFreshMs;
    let score, level, label, reasons;
    if (S.lastAI && (aiFresh || !S.running)) {
      score = S.lastAI.final_score;
      level = S.lastAI.level;
      reasons = S.lastAI.reasons || [];
      label = 'Nguồn: tầng AI Python (đoạn #' + S.lastAI.seq_no + ')';
      $('score-text').textContent = S.lastAI.text_score == null ? '–' : String(S.lastAI.text_score);
      $('score-audio').textContent = S.lastAI.audio_score == null ? '–' : String(S.lastAI.audio_score);
      $('badge-synth').hidden = !S.lastAI.is_synthetic_suspected;
    } else {
      score = rule.score;
      level = rule.level;
      reasons = rule.reasons;
      label = S.aiMode ? 'Điểm TẠM từ luật JS – đang chờ AI' : 'Chế độ dự phòng: luật từ khóa trên trình duyệt';
    }
    if (LEVEL_RANK[level] > LEVEL_RANK[S.maxLevel]) S.maxLevel = level;
    if (score > S.maxScore) S.maxScore = score;
    renderRisk(score, level, label);
    renderReasons(reasons);
    renderAlert(level, reasons);
    $('score-max').textContent = S.maxScore + ' (' + LEVEL_LABELS[S.maxLevel] + ')';
  }

  /* ------------------------------ Kết thúc ----------------------------- */
  async function stopCall() {
    if (!S || !S.running || S.stopping) return;
    const st = S;
    st.stopping = true;
    setControls('stopping');
    if (speech) { speech.stop(); speech = null; }
    if (audio) { await audio.stop(); audio = null; }     // đẩy nốt PCM cuối vào onPcm
    st.running = false;
    spectrum.stop();
    st.timers.forEach((t) => clearInterval(t));
    st.timers = [];

    // Đoạn cuối chưa đủ độ dài: vẫn chốt nếu dài >= 1 giây
    const remain = st.samples - st.seq * SEG_SAMPLES;
    if (remain >= RATE) {
      st.running = true;               // cho phép closeSegment gửi HTTP lần cuối
      closeSegment(st.seq, true);
      st.running = false;
    }

    // Chờ AI xử lý nốt các đoạn còn lại (tối đa 15 giây)
    if (st.stream && st.stream.isOpen) {
      await new Promise((resolve) => {
        st.summaryWait = resolve;
        st.stream.stop();
        setTimeout(resolve, 15000);
      });
      if (st.stream) st.stream.close();
    }
    const t0 = Date.now();
    while (st.pending > 0 && Date.now() - t0 < 15000) await sleep(200);

    st.endedAt = new Date();
    updateDisplay();
    await saveCall(true);
    st.stopping = false;
    setControls(false);
    $('verdict-card').hidden = false;
    setBadge('badge-mode', 'Chế độ: đã kết thúc', '');
  }

  /* ------------------------------ Lưu MySQL ---------------------------- */
  function cleanSeg(s) {
    return {
      seq_no: s.seq_no,
      start_ms: s.start_ms,
      end_ms: Math.max(s.end_ms, s.start_ms),
      transcript: String(s.transcript || '').slice(0, 2000),
      text_source: s.text_source || 'manual',
      rule_score: s.rule_score || 0,
      text_score: s.text_score == null ? null : s.text_score,
      audio_score: s.audio_score == null ? null : s.audio_score,
      final_score: s.final_score || 0,
      level: s.level || 'low',
      is_synthetic_suspected: !!s.is_synthetic_suspected,
      reasons: s.reasons || []
    };
  }

  async function saveCall(final) {
    const st = S;
    if (!st) return;
    if (st.saving) {
      if (!final) return;
      const t0 = Date.now();
      while (st.saving && Date.now() - t0 < 10000) await sleep(150);
    }
    if (!final && st.dirty.size === 0) return;

    const sent = new Map();
    const segs = [];
    Array.from(st.dirty).sort((a, b) => a - b).slice(0, 700).forEach((seq) => {
      const s = st.segments.get(seq);
      if (s) { segs.push(cleanSeg(s)); sent.set(seq, s._v); }
    });

    const payload = {
      call_uuid: st.callUuid,
      source: st.source,
      caller_number: st.caller || null,
      started_at: toLocalIso(st.startedAt),
      ended_at: final && st.endedAt ? toLocalIso(st.endedAt) : null,
      consent_notified: true,
      analysis_mode: st.everAI ? 'ai' : 'rules',
      agent_verdict: st.verdict,
      segments: segs
    };

    st.saving = true;
    try {
      const r = await fetch('api/save_call.php', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CFG.csrf },
        body: JSON.stringify(payload)
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok || !data.ok) {
        const e = new Error(data.error || ('HTTP ' + r.status));
        e.status = r.status;
        throw e;
      }
      sent.forEach((v, seq) => {
        const s = st.segments.get(seq);
        if (s && s._v === v) st.dirty.delete(seq);   // đoạn bị sửa trong lúc lưu thì để lần sau
      });
      st.saved = true;
      st.callId = data.call_id;
      const now = new Date();
      $('save-status').textContent = 'Đã lưu lúc ' + pad2(now.getHours()) + ':' + pad2(now.getMinutes()) + ':' + pad2(now.getSeconds()) +
        ' (cuộc gọi #' + data.call_id + (data.alerts_created ? ', thêm ' + data.alerts_created + ' cảnh báo' : '') + ')';
    } catch (err) {
      $('save-status').textContent = 'Lưu thất bại: ' + err.message;
      if (err.status === 401) showMsg('Phiên đăng nhập hết hạn – hãy đăng nhập lại ở tab khác rồi bấm xác nhận để lưu.', 'error');
    } finally {
      st.saving = false;
    }
  }

  async function setVerdict(v) {
    if (!S || S.running) return;
    S.verdict = v;
    $('verdict-msg').textContent = 'Đang lưu xác nhận…';
    await saveCall(true);
    $('verdict-msg').textContent = 'Đã ghi nhận: ' + (v === 'scam' ? 'lừa đảo' : v === 'legit' ? 'cuộc gọi bình thường' : 'chưa chắc') +
      '. Phản hồi này giúp đo tỉ lệ báo nhầm.';
  }

  /* ------------------------- Thử nhanh bằng văn bản -------------------- */
  async function testText() {
    const text = $('test-text').value.trim();
    const out = $('test-result');
    if (!text) return;
    await rulesReady;
    if (S && S.running) {
      addFinal(text, 'manual');
      $('test-text').value = '';
      out.textContent = 'Đã thêm câu vào lời thoại của cuộc gọi đang diễn ra.';
      return;
    }
    const rule = VDRules.analyze(text);
    out.innerHTML = '';
    const p1 = document.createElement('p');
    p1.innerHTML = '<b>Luật JS:</b> ' + rule.score + '/100 – mức <span class="lvl lvl-' + rule.level + '">' +
      LEVEL_LABELS[rule.level] + '</span>';
    out.appendChild(p1);
    const ul = document.createElement('ul');
    rule.reasons.slice(0, 6).forEach((r) => {
      const li = document.createElement('li');
      li.textContent = r.detail;
      ul.appendChild(li);
    });
    out.appendChild(ul);

    if (!$('opt-ai').checked) return;
    const p2 = document.createElement('p');
    p2.textContent = 'Đang hỏi tầng AI…';
    out.appendChild(p2);
    const h = await ai.health(1500);
    if (!h) { p2.textContent = 'AI không khả dụng – chỉ có điểm luật (chế độ dự phòng).'; return; }
    try {
      const r = await ai.analyze({ callUuid: uuidv4(), seqNo: 0, text: text, textSource: 'manual' });
      p2.innerHTML = '<b>AI (' + VDRules.escapeHtml((h.engines && h.engines.text) || '?') + '):</b> văn bản ' + r.text_score +
        '/100 → điểm cuối ' + r.final_score + ' – mức <span class="lvl lvl-' + r.level + '">' + LEVEL_LABELS[r.level] + '</span>';
    } catch (err) {
      p2.textContent = 'AI lỗi: ' + err.message;
    }
  }

  /* ------------------------------ Sự kiện ------------------------------ */
  document.querySelectorAll('input[name="source"]').forEach((r) => {
    r.addEventListener('change', () => { $('file-field').hidden = sourceChoice() !== 'file'; });
  });
  $('opt-webspeech').checked = CFG.webSpeechDefault;
  $('btn-start').addEventListener('click', startCall);
  $('btn-stop').addEventListener('click', stopCall);
  $('btn-test').addEventListener('click', testText);
  $('test-text').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) testText();
  });
  document.querySelectorAll('[data-verdict]').forEach((b) => {
    b.addEventListener('click', () => setVerdict(b.getAttribute('data-verdict')));
  });
  window.addEventListener('beforeunload', (e) => {
    if (S && S.running) { e.preventDefault(); e.returnValue = ''; }
  });

  // Kiểm tra AI ngay khi mở trang để nhân viên biết đang ở chế độ nào
  ai.health(2000).then((h) => {
    if (h && h.status === 'ok') {
      const eng = h.engines || {};
      setBadge('badge-ai', 'AI sẵn sàng: STT ' + eng.stt + ' · văn bản ' + eng.text + ' · âm thanh ' + eng.audio, 'ok');
    } else {
      setBadge('badge-ai', 'AI chưa chạy – sẽ dùng luật từ khóa', 'warn');
    }
  });
})();
