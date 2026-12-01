/* =========================================================================
 * rules.js – Bộ luật từ khóa chấm điểm rủi ro SƠ BỘ ngay trên trình duyệt.
 *
 * - Đọc luật từ assets/data/scam_patterns.json (nguồn duy nhất, Python cũng
 *   đọc chung file này nên điểm JS và điểm luật bên Python giống nhau).
 * - Điểm ở đây CHỈ HIỂN THỊ TẠM. Khi tầng AI Python có kết quả thì kết quả
 *   Python thắng (quy tắc kiến trúc số 1).
 * - Giảm báo nhầm: muốn lên mức "cao" phải khớp >= 2 nhóm dấu hiệu khác nhau,
 *   và có nhóm "benign" (lời khuyên an toàn) để trừ điểm.
 * ========================================================================= */
(function (global) {
  'use strict';

  const LEVEL_LABELS = { low: 'Thấp', medium: 'Trung bình', high: 'Cao' };

  let DATA = null;          // dữ liệu luật đã chuẩn hóa
  let loadingPromise = null;

  /** Chuẩn hóa: NFC, chữ thường, mọi ký tự không phải chữ/số thành khoảng trắng. */
  function normalize(text) {
    return String(text || '')
      .normalize('NFC')
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu, ' ')
      .trim();
  }

  /** Bỏ dấu tiếng Việt (dùng khi người dùng gõ/nhận dạng ra chữ không dấu). */
  function stripDiacritics(text) {
    return String(text || '')
      .normalize('NFD')
      .replace(/[̀-ͯ]/g, '')
      .replace(/đ/g, 'd')
      .replace(/Đ/g, 'D')
      .normalize('NFC');
  }

  function levelOf(score) {
    if (!DATA) return 'low';
    if (score >= DATA.thresholds.high) return 'high';
    if (score >= DATA.thresholds.medium) return 'medium';
    return 'low';
  }

  /** Chuẩn bị trước từ khóa (có dấu + không dấu) để so khớp nhanh. */
  function prepare(raw) {
    const data = {
      thresholds: raw.thresholds || { medium: 40, high: 70 },
      factor: typeof raw.same_category_factor === 'number' ? raw.same_category_factor : 0.5,
      minCats: raw.min_categories_for_high || 2,
      combos: Array.isArray(raw.combos) ? raw.combos : [],
      patterns: [],
      byCode: {}
    };
    (raw.patterns || []).forEach(function (p) {
      const kws = (p.keywords || []).map(function (k) {
        const acc = normalize(k);
        return { raw: k, acc: acc, plain: stripDiacritics(acc) };
      }).filter(function (k) { return k.acc.length > 0; });
      const item = {
        code: p.code, name: p.name, category: p.category,
        weight: Number(p.weight) || 0, advice: p.advice || '', keywords: kws
      };
      data.patterns.push(item);
      data.byCode[item.code] = item;
    });
    return data;
  }

  /** Tải file luật (gọi một lần lúc mở trang). */
  function load(url) {
    if (loadingPromise) return loadingPromise;
    loadingPromise = fetch(url, { cache: 'no-cache', credentials: 'same-origin' })
      .then(function (res) {
        if (!res.ok) throw new Error('Không tải được bộ luật (HTTP ' + res.status + ')');
        return res.json();
      })
      .then(function (raw) { DATA = prepare(raw); return DATA; });
    return loadingPromise;
  }

  function emptyResult() {
    return { score: 0, level: 'low', reasons: [], categories: [], capped: false, highlights: [] };
  }

  /**
   * Phân tích một đoạn văn bản.
   * Trả về { score 0-100, level, reasons[], categories[], capped, highlights[] }.
   * Thuật toán này được sao y ở ai_service/rules_engine.py – sửa một bên thì sửa cả hai.
   */
  function analyze(text) {
    if (!DATA) return emptyResult();
    const norm = normalize(text);
    if (!norm) return emptyResult();

    const plain = stripDiacritics(norm);
    const accented = plain !== norm;              // văn bản có dấu -> so khớp có dấu
    const hay = ' ' + (accented ? norm : plain) + ' ';

    // 1) Tìm các mẫu khớp
    const matches = [];
    DATA.patterns.forEach(function (p) {
      const hits = [];
      p.keywords.forEach(function (k) {
        const needle = ' ' + (accented ? k.acc : k.plain) + ' ';
        if (hay.indexOf(needle) !== -1) hits.push(k.raw);
      });
      if (hits.length) matches.push({ p: p, hits: hits });
    });

    // 2) Cộng điểm theo nhóm: mẫu mạnh nhất của nhóm tính đủ, các mẫu sau tính 50%
    const byCat = {};
    matches.forEach(function (m) {
      if (m.p.weight > 0) {
        (byCat[m.p.category] = byCat[m.p.category] || []).push(m);
      }
    });

    let score = 0;
    const reasons = [];
    Object.keys(byCat).forEach(function (cat) {
      byCat[cat].sort(function (a, b) {
        return (b.p.weight - a.p.weight) || (a.p.code < b.p.code ? -1 : a.p.code > b.p.code ? 1 : 0);
      });
      byCat[cat].forEach(function (m, i) {
        const w = i === 0 ? m.p.weight : m.p.weight * DATA.factor;
        score += w;
        reasons.push({
          code: m.p.code, name: m.p.name, category: cat, source: 'rules', weight: w,
          hits: m.hits, detail: m.p.name + ': “' + m.hits.slice(0, 3).join('”, “') + '”'
        });
      });
    });
    const categories = Object.keys(byCat);

    // 3) Điểm cộng khi các nhóm dấu hiệu xuất hiện cùng nhau
    DATA.combos.forEach(function (c) {
      const ok = (c.if_all || []).every(function (cat) { return categories.indexOf(cat) !== -1; });
      if (ok) {
        score += c.bonus;
        reasons.push({ code: c.code, name: c.detail, category: 'combo', source: 'rules', weight: c.bonus, hits: [], detail: c.detail });
      }
    });

    // 4) Trừ điểm khi có câu cảnh báo an toàn / hướng về kênh chính thức
    matches.forEach(function (m) {
      if (m.p.weight < 0) {
        score += m.p.weight;
        reasons.push({
          code: m.p.code, name: m.p.name, category: m.p.category, source: 'rules', weight: m.p.weight,
          hits: m.hits, detail: m.p.name + ': “' + m.hits.slice(0, 3).join('”, “') + '”'
        });
      }
    });

    score = Math.max(0, Math.min(100, Math.round(score)));
    let level = levelOf(score);
    let capped = false;

    // 5) Chống báo nhầm: chưa đủ số nhóm dấu hiệu thì không cho lên "cao"
    if (level === 'high' && categories.length < DATA.minCats) {
      score = DATA.thresholds.high - 1;
      level = 'medium';
      capped = true;
      reasons.push({
        code: 'HIGH_GATED', name: 'Giới hạn mức', category: 'meta', source: 'rules', weight: 0, hits: [],
        detail: 'Chưa đủ ' + DATA.minCats + ' nhóm dấu hiệu khác nhau nên giữ ở mức trung bình (giảm báo nhầm)'
      });
    }

    reasons.sort(function (a, b) { return b.weight - a.weight; });

    const highlights = [];
    matches.forEach(function (m) {
      m.hits.forEach(function (h) { if (highlights.indexOf(h) === -1) highlights.push(h); });
    });

    return { score: score, level: level, reasons: reasons, categories: categories, capped: capped, highlights: highlights };
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function escapeRegExp(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  /**
   * Trả về HTML AN TOÀN: escape toàn bộ văn bản trước, sau đó mới bọc <mark>
   * quanh từ khóa (từ khóa chỉ gồm chữ/số/khoảng trắng nên không phá HTML).
   */
  function highlight(text, words) {
    let html = escapeHtml(text || '');
    const list = (words || []).filter(Boolean).sort(function (a, b) { return b.length - a.length; });
    if (!list.length) return html;
    const re = new RegExp('(' + list.map(function (w) { return escapeRegExp(escapeHtml(w)); }).join('|') + ')', 'giu');
    return html.replace(re, '<mark>$1</mark>');
  }

  function getPattern(code) {
    return DATA && DATA.byCode[code] ? DATA.byCode[code] : null;
  }

  global.VDRules = {
    load: load,
    analyze: analyze,
    levelOf: levelOf,
    normalize: normalize,
    stripDiacritics: stripDiacritics,
    highlight: highlight,
    escapeHtml: escapeHtml,
    getPattern: getPattern,
    isLoaded: function () { return DATA !== null; },
    LEVEL_LABELS: LEVEL_LABELS
  };
})(window);
