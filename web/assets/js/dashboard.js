/* =========================================================================
 * dashboard.js – Tải thống kê (api/stats.php) và cảnh báo (api/alerts.php),
 * vẽ biểu đồ bằng charts.js và xử lý nút xác nhận/báo nhầm.
 * ========================================================================= */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
  const LEVEL_LABELS = { low: 'Thấp', medium: 'Trung bình', high: 'Cao' };
  let currentRange = 'day';

  function setMsg(text) { $('dash-msg').textContent = text || ''; }

  async function getJson(url) {
    const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store' });
    const data = await r.json().catch(() => ({}));
    if (r.status === 401) { window.location.href = 'login.php'; throw new Error('Hết phiên đăng nhập'); }
    if (!r.ok || !data.ok) throw new Error(data.error || ('HTTP ' + r.status));
    return data;
  }

  function fmtDate(s) {
    // "2026-12-01 09:30:00" -> "01/12 09:30"
    const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})/.exec(s || '');
    return m ? m[3] + '/' + m[2] + ' ' + m[4] + ':' + m[5] : (s || '—');
  }

  async function loadStats() {
    setMsg('Đang tải thống kê…');
    try {
      const d = await getJson('api/stats.php?range=' + encodeURIComponent(currentRange));
      $('kpi-total').textContent = d.totals.total;
      $('kpi-high').textContent = d.totals.high;
      $('kpi-open').textContent = d.totals.open_alerts;
      $('kpi-fp').textContent = d.false_positive_rate == null ? 'chưa đủ dữ liệu' : Math.round(d.false_positive_rate * 100) + '%';
      if (!VDCharts.available()) {
        setMsg('Không tải được Chart.js (cần mạng tới cdn.jsdelivr.net) – vẫn xem được số liệu.');
        return;
      }
      VDCharts.trendChart($('chart-trend'), d.series);
      VDCharts.levelDoughnut($('chart-levels'), d.totals);
      VDCharts.topPatternsChart($('chart-patterns'), d.top_patterns);
      $('pattern-empty').hidden = d.top_patterns.length > 0;
      setMsg('Dữ liệu ' + d.from.split('-').reverse().join('/') + ' – ' + d.to.split('-').reverse().join('/'));
    } catch (err) {
      setMsg('Lỗi tải thống kê: ' + err.message);
    }
  }

  function cell(text, cls) {
    const td = document.createElement('td');
    if (cls) td.className = cls;
    td.textContent = text;
    return td;
  }

  async function loadAlerts() {
    const body = $('alerts-body');
    try {
      const d = await getJson('api/alerts.php?status=open&limit=15');
      body.innerHTML = '';
      if (!d.items.length) {
        const tr = document.createElement('tr');
        const td = cell('Không có cảnh báo đang mở.', 'muted');
        td.colSpan = 6;
        tr.appendChild(td);
        body.appendChild(tr);
        return;
      }
      d.items.forEach((a) => {
        const tr = document.createElement('tr');
        tr.appendChild(cell(fmtDate(a.created_at)));
        const tdLevel = document.createElement('td');
        const pill = document.createElement('span');
        pill.className = 'pill pill-' + a.level;
        pill.textContent = LEVEL_LABELS[a.level] + ' · ' + a.score;
        tdLevel.appendChild(pill);
        tr.appendChild(tdLevel);
        const showPattern = a.pattern_name && a.message.indexOf(a.pattern_name) === -1;
        tr.appendChild(cell(a.message + (showPattern ? ' [' + a.pattern_name + ']' : '')));
        tr.appendChild(cell(a.source === 'ai' ? 'AI' : 'Luật'));
        const tdCall = document.createElement('td');
        const link = document.createElement('a');
        link.href = 'history.php?id=' + encodeURIComponent(a.call_id);
        link.textContent = '#' + a.call_id + (a.caller_masked ? ' · ' + a.caller_masked : '');
        tdCall.appendChild(link);
        tr.appendChild(tdCall);
        const tdAct = document.createElement('td');
        [['confirm', 'Đúng lừa đảo', 'btn-danger'], ['false_positive', 'Báo nhầm', ''], ['acknowledge', 'Đã xem', '']].forEach((b) => {
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'btn btn-sm ' + b[2];
          btn.textContent = b[1];
          btn.addEventListener('click', () => updateAlert(a.id, b[0], btn));
          tdAct.appendChild(btn);
          tdAct.appendChild(document.createTextNode(' '));
        });
        tr.appendChild(tdAct);
        body.appendChild(tr);
      });
    } catch (err) {
      body.innerHTML = '';
      const tr = document.createElement('tr');
      const td = cell('Lỗi tải cảnh báo: ' + err.message, 'muted');
      td.colSpan = 6;
      tr.appendChild(td);
      body.appendChild(tr);
    }
  }

  async function updateAlert(id, action, btn) {
    btn.disabled = true;
    try {
      const r = await fetch('api/alerts.php', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify({ alert_id: id, action: action })
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
      await Promise.all([loadAlerts(), loadStats()]);
    } catch (err) {
      btn.disabled = false;
      setMsg('Không cập nhật được cảnh báo: ' + err.message);
    }
  }

  document.querySelectorAll('[data-range]').forEach((b) => {
    b.addEventListener('click', () => {
      currentRange = b.getAttribute('data-range');
      document.querySelectorAll('[data-range]').forEach((x) => x.classList.toggle('active', x === b));
      loadStats();
    });
  });

  loadStats();
  loadAlerts();
})();
