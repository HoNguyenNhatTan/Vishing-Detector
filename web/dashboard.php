<?php
/**
 * dashboard.php – Tổng quan: chỉ số chính, xu hướng theo ngày/tuần, phân bố
 * mức rủi ro, kịch bản hay gặp, cảnh báo đang mở. Admin xem thêm nhật ký
 * kiểm toán và các số gọi đến nghi vấn.
 */
declare(strict_types=1);

require_once __DIR__ . '/includes/auth.php';

$user = require_login();
$admin = is_admin($user);

$auditRows = [];
$profiles = [];
if ($admin) {
    $auditRows = db()->query(
        'SELECT l.created_at, l.action, l.target_type, l.target_id, l.ip_address, u.username
         FROM audit_logs l LEFT JOIN users u ON u.id = l.user_id
         ORDER BY l.id DESC LIMIT 15'
    )->fetchAll();
    $profiles = db()->query(
        'SELECT phone_masked, total_calls, high_risk_calls, max_score, last_seen_at
         FROM attacker_profiles ORDER BY high_risk_calls DESC, max_score DESC LIMIT 6'
    )->fetchAll();
}

$pageTitle = 'Tổng quan';
$activeNav = 'dashboard';
$useChart = true;
$pageScripts = ['assets/js/charts.js', 'assets/js/dashboard.js'];
require __DIR__ . '/includes/header.php';
?>
<div class="toolbar">
  <h1>Tổng quan <?= $admin ? '(toàn hệ thống)' : '(cuộc gọi của bạn)' ?></h1>
  <span class="seg-btns" role="group" aria-label="Chọn khoảng thời gian">
    <button type="button" data-range="day" class="active">30 ngày</button>
    <button type="button" data-range="week">12 tuần</button>
  </span>
  <a class="btn btn-primary" href="live.php">+ Giám sát cuộc gọi mới</a>
  <span id="dash-msg" class="muted small"></span>
</div>

<div class="grid grid-4">
  <div class="card kpi"><div class="kpi-value" id="kpi-total">–</div><div class="kpi-label">Cuộc gọi</div></div>
  <div class="card kpi kpi-high"><div class="kpi-value" id="kpi-high">–</div><div class="kpi-label">Rủi ro cao</div></div>
  <div class="card kpi kpi-medium"><div class="kpi-value" id="kpi-open">–</div><div class="kpi-label">Cảnh báo đang mở</div></div>
  <div class="card kpi"><div class="kpi-value" id="kpi-fp">–</div><div class="kpi-label">Tỉ lệ báo nhầm (theo nhân viên)</div></div>
</div>

<div class="grid grid-3">
  <section class="card span-2">
    <h2>Xu hướng cuộc gọi theo mức rủi ro</h2>
    <div class="chart-box tall"><canvas id="chart-trend"></canvas></div>
  </section>
  <section class="card">
    <h2>Phân bố mức rủi ro</h2>
    <div class="chart-box tall"><canvas id="chart-levels"></canvas></div>
  </section>
</div>

<div class="grid grid-3">
  <section class="card">
    <h2>Kịch bản lừa đảo hay gặp</h2>
    <div class="chart-box tall"><canvas id="chart-patterns"></canvas></div>
    <p class="muted small" id="pattern-empty" hidden>Chưa có cảnh báo trong khoảng thời gian này.</p>
  </section>
  <section class="card span-2">
    <h2>Cảnh báo đang mở</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Thời gian</th><th>Mức</th><th>Nội dung</th><th>Nguồn</th><th>Cuộc gọi</th><th>Xử lý</th></tr></thead>
        <tbody id="alerts-body"><tr><td colspan="6" class="muted">Đang tải…</td></tr></tbody>
      </table>
    </div>
    <p class="muted small">“Báo nhầm” giúp đo tỉ lệ false positive thật – ưu tiên số 1 của hệ thống.</p>
  </section>
</div>

<?php if ($admin): ?>
<div class="grid grid-2">
  <section class="card">
    <h2>Số gọi đến nghi vấn (đã ẩn danh)</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Số (đã che)</th><th>Số cuộc</th><th>Rủi ro cao</th><th>Điểm cao nhất</th><th>Lần cuối</th></tr></thead>
        <tbody>
<?php if (!$profiles): ?>
          <tr><td colspan="5" class="muted">Chưa có dữ liệu.</td></tr>
<?php endif; ?>
<?php foreach ($profiles as $p): ?>
          <tr>
            <td><?= e($p['phone_masked']) ?></td>
            <td><?= (int) $p['total_calls'] ?></td>
            <td><?= (int) $p['high_risk_calls'] ?></td>
            <td><?= (int) $p['max_score'] ?></td>
            <td><?= e(fmt_dt($p['last_seen_at'])) ?></td>
          </tr>
<?php endforeach; ?>
        </tbody>
      </table>
    </div>
  </section>
  <section class="card">
    <h2>Nhật ký kiểm toán gần đây</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Thời gian</th><th>Người dùng</th><th>Hành động</th><th>Đối tượng</th><th>IP</th></tr></thead>
        <tbody>
<?php foreach ($auditRows as $l): ?>
          <tr>
            <td><?= e(fmt_dt($l['created_at'], 'd/m H:i:s')) ?></td>
            <td><?= e($l['username'] ?? '—') ?></td>
            <td><?= e($l['action']) ?></td>
            <td><?= e(($l['target_type'] ?? '') . ($l['target_id'] ? ' #' . $l['target_id'] : '')) ?></td>
            <td><?= e($l['ip_address']) ?></td>
          </tr>
<?php endforeach; ?>
        </tbody>
      </table>
    </div>
  </section>
</div>
<?php endif; ?>
<?php require __DIR__ . '/includes/footer.php'; ?>
