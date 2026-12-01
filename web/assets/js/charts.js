/* =========================================================================
 * charts.js – Các hàm vẽ biểu đồ bằng Chart.js (dùng chung cho live.php và
 * dashboard.php). Nếu Chart.js không tải được (mất mạng tới CDN) thì trang
 * vẫn chạy, chỉ không có biểu đồ.
 * ========================================================================= */
(function (global) {
  'use strict';

  const COLORS = {
    low: '#2e9d5b',
    medium: '#d99a06',
    high: '#d64545',
    primary: '#3b6fd8',
    muted: '#8a94a6'
  };
  const LEVEL_LABELS = { low: 'Thấp', medium: 'Trung bình', high: 'Cao' };

  function available() { return typeof global.Chart !== 'undefined'; }

  function cssVar(name, fallback) {
    const v = getComputedStyle(document.body).getPropertyValue(name).trim();
    return v || fallback;
  }

  function baseOptions() {
    const text = cssVar('--text-muted', '#5b6475');
    const grid = cssVar('--grid', 'rgba(128,128,128,0.18)');
    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 250 },
      plugins: { legend: { labels: { color: text, boxWidth: 12 } } },
      scales: {
        x: { ticks: { color: text }, grid: { color: grid } },
        y: { ticks: { color: text }, grid: { color: grid } }
      }
    };
  }

  /** Vẽ lại: hủy biểu đồ cũ trên cùng canvas trước khi tạo mới. */
  function render(canvas, config) {
    if (!available() || !canvas) return null;
    const old = global.Chart.getChart(canvas);
    if (old) old.destroy();
    return new global.Chart(canvas, config);
  }

  /* --------------------- Biểu đồ điểm theo thời gian (live) ------------- */
  function createTimeline(canvas) {
    const stub = { upsert: function () {}, reset: function () {} };
    if (!available() || !canvas) return stub;
    const opts = baseOptions();
    opts.scales.y.min = 0;
    opts.scales.y.max = 100;
    opts.scales.x.title = { display: true, text: 'Thời điểm trong cuộc gọi', color: cssVar('--text-muted', '#5b6475') };
    opts.interaction = { mode: 'index', intersect: false };

    const chart = render(canvas, {
      type: 'line',
      data: {
        labels: [],
        datasets: [
          {
            label: 'Điểm cuối (AI thắng nếu có)', data: [], borderColor: COLORS.primary,
            backgroundColor: 'rgba(59,111,216,0.12)', fill: true, tension: 0.25,
            pointRadius: 4, pointBackgroundColor: []
          },
          {
            label: 'Điểm luật JS (tạm)', data: [], borderColor: COLORS.muted,
            borderDash: [5, 4], pointRadius: 0, tension: 0.25, fill: false
          },
          {
            label: 'Ngưỡng cao (70)', data: [], borderColor: 'rgba(214,69,69,0.5)',
            borderWidth: 1, pointRadius: 0, fill: false
          },
          {
            label: 'Ngưỡng trung bình (40)', data: [], borderColor: 'rgba(217,154,6,0.5)',
            borderWidth: 1, pointRadius: 0, fill: false
          }
        ]
      },
      options: opts
    });
    const seqs = [];

    return {
      /** Thêm hoặc cập nhật điểm của đoạn seq. */
      upsert: function (seq, label, finalScore, ruleScore, level) {
        let i = seqs.indexOf(seq);
        if (i === -1) {
          // chèn đúng thứ tự seq
          i = 0;
          while (i < seqs.length && seqs[i] < seq) i++;
          seqs.splice(i, 0, seq);
          chart.data.labels.splice(i, 0, label);
          chart.data.datasets[0].data.splice(i, 0, finalScore);
          chart.data.datasets[0].pointBackgroundColor.splice(i, 0, COLORS[level] || COLORS.primary);
          chart.data.datasets[1].data.splice(i, 0, ruleScore);
          chart.data.datasets[2].data.splice(i, 0, 70);
          chart.data.datasets[3].data.splice(i, 0, 40);
        } else {
          chart.data.datasets[0].data[i] = finalScore;
          chart.data.datasets[0].pointBackgroundColor[i] = COLORS[level] || COLORS.primary;
          chart.data.datasets[1].data[i] = ruleScore;
        }
        chart.update('none');
      },
      reset: function () {
        seqs.length = 0;
        chart.data.labels = [];
        chart.data.datasets.forEach(function (d) { d.data = []; });
        chart.data.datasets[0].pointBackgroundColor = [];
        chart.update('none');
      }
    };
  }

  /* --------------------------- Biểu đồ dashboard ------------------------ */
  function trendChart(canvas, series) {
    const opts = baseOptions();
    opts.scales.x.stacked = true;
    opts.scales.y.stacked = true;
    opts.scales.y.title = { display: true, text: 'Số cuộc gọi', color: cssVar('--text-muted', '#5b6475') };
    opts.scales.y.beginAtZero = true;
    opts.scales.y2 = {
      position: 'right', min: 0, max: 100,
      grid: { drawOnChartArea: false },
      ticks: { color: cssVar('--text-muted', '#5b6475') },
      title: { display: true, text: 'Điểm TB', color: cssVar('--text-muted', '#5b6475') }
    };
    opts.interaction = { mode: 'index', intersect: false };
    return render(canvas, {
      type: 'bar',
      data: {
        labels: series.map(function (s) { return s.label; }),
        datasets: [
          { label: LEVEL_LABELS.low, data: series.map(function (s) { return s.low; }), backgroundColor: COLORS.low, stack: 'calls' },
          { label: LEVEL_LABELS.medium, data: series.map(function (s) { return s.medium; }), backgroundColor: COLORS.medium, stack: 'calls' },
          { label: LEVEL_LABELS.high, data: series.map(function (s) { return s.high; }), backgroundColor: COLORS.high, stack: 'calls' },
          {
            label: 'Điểm rủi ro TB', type: 'line', yAxisID: 'y2',
            data: series.map(function (s) { return s.avg_score; }),
            borderColor: COLORS.primary, backgroundColor: COLORS.primary, tension: 0.3, pointRadius: 2, spanGaps: true
          }
        ]
      },
      options: opts
    });
  }

  function levelDoughnut(canvas, totals) {
    const opts = baseOptions();
    delete opts.scales;
    opts.cutout = '62%';
    return render(canvas, {
      type: 'doughnut',
      data: {
        labels: [LEVEL_LABELS.low, LEVEL_LABELS.medium, LEVEL_LABELS.high],
        datasets: [{
          data: [totals.low || 0, totals.medium || 0, totals.high || 0],
          backgroundColor: [COLORS.low, COLORS.medium, COLORS.high],
          borderWidth: 0
        }]
      },
      options: opts
    });
  }

  function topPatternsChart(canvas, items) {
    const opts = baseOptions();
    opts.indexAxis = 'y';
    opts.plugins.legend.display = false;
    opts.scales.x.beginAtZero = true;
    opts.scales.x.ticks.precision = 0;
    return render(canvas, {
      type: 'bar',
      data: {
        labels: items.map(function (p) { return p.name; }),
        datasets: [{ label: 'Số cảnh báo', data: items.map(function (p) { return p.count; }), backgroundColor: COLORS.primary }]
      },
      options: opts
    });
  }

  global.VDCharts = {
    available: available,
    createTimeline: createTimeline,
    trendChart: trendChart,
    levelDoughnut: levelDoughnut,
    topPatternsChart: topPatternsChart,
    COLORS: COLORS,
    LEVEL_LABELS: LEVEL_LABELS
  };
})(window);
