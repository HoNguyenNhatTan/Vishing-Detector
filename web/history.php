<?php
/**
 * history.php – Lịch sử cuộc gọi (lọc + phân trang) và trang chi tiết
 * (history.php?id=123) gồm từng đoạn, điểm, lý do và cảnh báo.
 * Nhân viên chỉ thấy cuộc gọi của mình; admin thấy toàn bộ.
 */
declare(strict_types=1);

require_once __DIR__ . '/includes/auth.php';

$user = require_login();
$admin = is_admin($user);
$pdo = db();

/* --------------------- POST: nhân viên cập nhật xác nhận ------------------ */
if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
    require_csrf();
    $callId = int_in_range($_POST['call_id'] ?? null, 1, PHP_INT_MAX);
    $verdict = $_POST['agent_verdict'] ?? '';
    if ($callId === null || !in_array($verdict, ['unknown', 'scam', 'legit'], true)) {
        flash('error', 'Dữ liệu không hợp lệ.');
        redirect('history.php');
    }
    $st = $pdo->prepare('SELECT agent_id FROM calls WHERE id = ?');
    $st->execute([$callId]);
    $owner = $st->fetchColumn();
    if ($owner === false || (!$admin && (int) $owner !== $user['id'])) {
        flash('error', 'Không tìm thấy cuộc gọi hoặc bạn không có quyền.');
        redirect('history.php');
    }
    $pdo->prepare('UPDATE calls SET agent_verdict = ? WHERE id = ?')->execute([$verdict, $callId]);
    audit_log($user['id'], 'verdict_update', 'call', $callId, ['verdict' => $verdict]);
    flash('ok', 'Đã cập nhật xác nhận của nhân viên.');
    redirect('history.php?id=' . $callId);
}

$verdictLabels = ['unknown' => 'Chưa xác nhận', 'scam' => 'Lừa đảo', 'legit' => 'Bình thường'];
$statusLabels = ['open' => 'Đang mở', 'acknowledged' => 'Đã xem', 'confirmed' => 'Xác nhận lừa đảo', 'false_positive' => 'Báo nhầm'];
$sourceLabels = ['mic' => 'Micro', 'file' => 'File audio', 'voip' => 'VoIP'];
$textSourceLabels = ['webspeech' => 'Web Speech', 'whisper' => 'Whisper', 'manual' => 'Nhập tay'];

$pageTitle = 'Lịch sử cuộc gọi';
$activeNav = 'history';

/* ------------------------------- Trang chi tiết --------------------------- */
$detailId = isset($_GET['id']) ? int_in_range($_GET['id'], 1, PHP_INT_MAX) : null;
if ($detailId !== null) {
    $st = $pdo->prepare(
        'SELECT c.*, u.full_name AS agent_name, ap.phone_masked
         FROM calls c JOIN users u ON u.id = c.agent_id
         LEFT JOIN attacker_profiles ap ON ap.id = c.attacker_profile_id
         WHERE c.id = ?'
    );
    $st->execute([$detailId]);
    $call = $st->fetch();
    if (!$call || (!$admin && (int) $call['agent_id'] !== $user['id'])) {
        http_response_code(404);
        require __DIR__ . '/includes/header.php';
        echo '<div class="card"><p>Không tìm thấy cuộc gọi hoặc bạn không có quyền xem.</p><a class="btn" href="history.php">← Quay lại</a></div>';
        require __DIR__ . '/includes/footer.php';
        exit;
    }
    $st = $pdo->prepare('SELECT * FROM call_segments WHERE call_id = ? ORDER BY seq_no');
    $st->execute([$detailId]);
    $segments = $st->fetchAll();
    $st = $pdo->prepare(
        'SELECT a.*, sp.name AS pattern_name, h.full_name AS handled_by_name
         FROM alerts a LEFT JOIN scam_patterns sp ON sp.id = a.pattern_id LEFT JOIN users h ON h.id = a.handled_by
         WHERE a.call_id = ? ORDER BY a.created_at'
    );
    $st->execute([$detailId]);
    $alerts = $st->fetchAll();

    $pageTitle = 'Cuộc gọi #' . $detailId;
    require __DIR__ . '/includes/header.php';
    ?>
<div class="toolbar">
  <a class="btn" href="history.php">← Danh sách</a>
  <h1>Cuộc gọi #<?= (int) $call['id'] ?></h1>
  <span class="pill pill-<?= e($call['risk_level']) ?>"><?= e(level_label($call['risk_level'])) ?> · <?= (int) $call['final_score'] ?>/100</span>
</div>

<div class="grid grid-2">
  <section class="card">
    <h2>Thông tin</h2>
    <dl class="kv">
      <dt>Bắt đầu</dt><dd><?= e(fmt_dt($call['started_at'], 'd/m/Y H:i:s')) ?></dd>
      <dt>Kết thúc</dt><dd><?= e(fmt_dt($call['ended_at'], 'd/m/Y H:i:s')) ?></dd>
      <dt>Thời lượng</dt><dd><?= e(fmt_duration((int) $call['duration_sec'])) ?></dd>
      <dt>Nhân viên</dt><dd><?= e($call['agent_name']) ?></dd>
      <dt>Số gọi đến</dt><dd><?= e($call['phone_masked'] ?? 'Không ghi nhận') ?></dd>
      <dt>Nguồn</dt><dd><?= e($sourceLabels[$call['source']] ?? $call['source']) ?></dd>
      <dt>Chế độ phân tích</dt><dd><?= $call['analysis_mode'] === 'ai' ? 'AI Python' : 'Luật từ khóa (dự phòng)' ?></dd>
      <dt>Nghi giọng tổng hợp</dt><dd><?= (int) $call['synthetic_suspected'] ? 'Có (chỉ là dấu hiệu tham khảo)' : 'Không' ?></dd>
      <dt>Đã thông báo ghi âm</dt><dd><?= (int) $call['consent_notified'] ? 'Có' : 'Không' ?></dd>
      <dt>Mã cuộc gọi</dt><dd><code><?= e($call['call_uuid']) ?></code></dd>
    </dl>
  </section>
  <section class="card">
    <h2>Xác nhận của nhân viên</h2>
    <p>Hiện tại: <b><?= e($verdictLabels[$call['agent_verdict']] ?? $call['agent_verdict']) ?></b></p>
    <form method="post" action="history.php">
      <?= csrf_field() ?>
      <input type="hidden" name="call_id" value="<?= (int) $call['id'] ?>">
      <div class="field">
        <label for="agent_verdict">Cập nhật</label>
        <select id="agent_verdict" name="agent_verdict">
<?php foreach ($verdictLabels as $k => $label): ?>
          <option value="<?= e($k) ?>" <?= $call['agent_verdict'] === $k ? 'selected' : '' ?>><?= e($label) ?></option>
<?php endforeach; ?>
        </select>
      </div>
      <button type="submit" class="btn btn-primary">Lưu</button>
    </form>
    <h3>Cảnh báo (<?= count($alerts) ?>)</h3>
<?php if (!$alerts): ?>
    <p class="muted">Không có cảnh báo.</p>
<?php else: ?>
    <ul class="reasons">
<?php foreach ($alerts as $a): ?>
      <li>
        <span class="pill pill-<?= e($a['level']) ?>"><?= e(level_label($a['level'])) ?> · <?= (int) $a['score'] ?></span>
        <?= e($a['message']) ?>
        <?= $a['pattern_name'] ? '<span class="tag">' . e($a['pattern_name']) . '</span>' : '' ?>
        <span class="muted small">– <?= e($statusLabels[$a['status']] ?? $a['status']) ?><?= $a['handled_by_name'] ? ' bởi ' . e($a['handled_by_name']) : '' ?></span>
      </li>
<?php endforeach; ?>
    </ul>
<?php endif; ?>
  </section>
</div>

<section class="card">
  <h2>Các đoạn (<?= count($segments) ?>)</h2>
  <div class="table-wrap">
    <table>
      <thead>
        <tr><th>#</th><th>Thời điểm</th><th>Lời thoại (đã che PII)</th><th>Luật</th><th>Văn bản AI</th><th>Âm thanh AI</th><th>Điểm cuối</th><th>Lý do</th></tr>
      </thead>
      <tbody>
<?php if (!$segments): ?>
        <tr><td colspan="8" class="muted">Chưa có đoạn nào được lưu.</td></tr>
<?php endif; ?>
<?php foreach ($segments as $s):
    $reasons = json_decode((string) ($s['reasons'] ?? '[]'), true) ?: [];
    ?>
        <tr>
          <td><?= (int) $s['seq_no'] ?></td>
          <td><?= e(fmt_duration(intdiv((int) $s['start_ms'], 1000))) ?>–<?= e(fmt_duration(intdiv((int) $s['end_ms'], 1000))) ?></td>
          <td>
            <?= $s['transcript_masked'] !== null && $s['transcript_masked'] !== '' ? e($s['transcript_masked']) : '<span class="muted">(im lặng / không có chữ)</span>' ?>
            <div class="muted small"><?= e($textSourceLabels[$s['text_source']] ?? $s['text_source']) ?><?= (int) $s['is_synthetic_suspected'] ? ' · nghi giọng tổng hợp' : '' ?></div>
          </td>
          <td><?= (int) $s['rule_score'] ?></td>
          <td><?= $s['text_score'] === null ? '–' : (int) $s['text_score'] ?></td>
          <td><?= $s['audio_score'] === null ? '–' : (int) $s['audio_score'] ?></td>
          <td><span class="pill pill-<?= e($s['risk_level']) ?>"><?= (int) $s['final_score'] ?></span></td>
          <td>
<?php foreach (array_slice($reasons, 0, 4) as $r): ?>
            <div class="small"><?= e(is_array($r) ? ($r['detail'] ?? $r['code'] ?? '') : '') ?></div>
<?php endforeach; ?>
          </td>
        </tr>
<?php endforeach; ?>
      </tbody>
    </table>
  </div>
</section>
<?php
    require __DIR__ . '/includes/footer.php';
    exit;
}

/* ------------------------------- Danh sách -------------------------------- */
$fLevel = $_GET['level'] ?? 'all';
$fVerdict = $_GET['verdict'] ?? 'all';
$fFrom = isset($_GET['from']) && $_GET['from'] !== '' ? parse_ymd($_GET['from']) : null;
$fTo = isset($_GET['to']) && $_GET['to'] !== '' ? parse_ymd($_GET['to']) : null;
$page = int_in_range($_GET['page'] ?? 1, 1, 100000) ?? 1;
$perPage = 20;

$where = ['1 = 1'];
$params = [];
if (!$admin) {
    $where[] = 'c.agent_id = ?';
    $params[] = $user['id'];
}
if (valid_level($fLevel) !== null) {
    $where[] = 'c.risk_level = ?';
    $params[] = $fLevel;
} else {
    $fLevel = 'all';
}
if (in_array($fVerdict, ['unknown', 'scam', 'legit'], true)) {
    $where[] = 'c.agent_verdict = ?';
    $params[] = $fVerdict;
} else {
    $fVerdict = 'all';
}
if ($fFrom) {
    $where[] = 'c.started_at >= ?';
    $params[] = $fFrom->format('Y-m-d 00:00:00');
}
if ($fTo) {
    $where[] = 'c.started_at < ?';
    $params[] = $fTo->modify('+1 day')->format('Y-m-d 00:00:00');
}
$whereSql = implode(' AND ', $where);

$st = $pdo->prepare("SELECT COUNT(*) FROM calls c WHERE $whereSql");
$st->execute($params);
$total = (int) $st->fetchColumn();
$pages = max(1, (int) ceil($total / $perPage));
$page = min($page, $pages);
$offset = ($page - 1) * $perPage;

$st = $pdo->prepare(
    "SELECT c.id, c.started_at, c.duration_sec, c.final_score, c.risk_level, c.analysis_mode, c.synthetic_suspected,
            c.agent_verdict, c.source, u.full_name AS agent_name, ap.phone_masked,
            (SELECT COUNT(*) FROM alerts a WHERE a.call_id = c.id) AS alert_count
     FROM calls c
     JOIN users u ON u.id = c.agent_id
     LEFT JOIN attacker_profiles ap ON ap.id = c.attacker_profile_id
     WHERE $whereSql
     ORDER BY c.started_at DESC, c.id DESC
     LIMIT $perPage OFFSET $offset"
);
$st->execute($params);
$calls = $st->fetchAll();

$query = static function (array $override) use ($fLevel, $fVerdict, $fFrom, $fTo): string {
    $q = array_filter([
        'level' => $fLevel !== 'all' ? $fLevel : null,
        'verdict' => $fVerdict !== 'all' ? $fVerdict : null,
        'from' => $fFrom?->format('Y-m-d'),
        'to' => $fTo?->format('Y-m-d'),
    ]);
    return 'history.php?' . http_build_query(array_merge($q, $override));
};

require __DIR__ . '/includes/header.php';
?>
<h1>Lịch sử cuộc gọi <?= $admin ? '(toàn hệ thống)' : '(của bạn)' ?></h1>

<form class="card filters" method="get" action="history.php">
  <div>
    <label class="label" for="f-level">Mức rủi ro</label>
    <select id="f-level" name="level">
      <option value="all">Tất cả</option>
<?php foreach (VD_LEVEL_LABELS as $k => $label): ?>
      <option value="<?= e($k) ?>" <?= $fLevel === $k ? 'selected' : '' ?>><?= e($label) ?></option>
<?php endforeach; ?>
    </select>
  </div>
  <div>
    <label class="label" for="f-verdict">Xác nhận</label>
    <select id="f-verdict" name="verdict">
      <option value="all">Tất cả</option>
<?php foreach ($verdictLabels as $k => $label): ?>
      <option value="<?= e($k) ?>" <?= $fVerdict === $k ? 'selected' : '' ?>><?= e($label) ?></option>
<?php endforeach; ?>
    </select>
  </div>
  <div>
    <label class="label" for="f-from">Từ ngày</label>
    <input type="date" id="f-from" name="from" value="<?= e($fFrom?->format('Y-m-d') ?? '') ?>">
  </div>
  <div>
    <label class="label" for="f-to">Đến ngày</label>
    <input type="date" id="f-to" name="to" value="<?= e($fTo?->format('Y-m-d') ?? '') ?>">
  </div>
  <div class="btn-row">
    <button type="submit" class="btn btn-primary">Lọc</button>
    <a class="btn" href="history.php">Xóa lọc</a>
  </div>
</form>

<section class="card">
  <p class="muted small">Tìm thấy <?= $total ?> cuộc gọi · trang <?= $page ?>/<?= $pages ?></p>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>#</th><th>Bắt đầu</th><th>Thời lượng</th>
<?php if ($admin): ?><th>Nhân viên</th><?php endif; ?>
          <th>Số gọi đến</th><th>Mức rủi ro</th><th>Chế độ</th><th>Cảnh báo</th><th>Xác nhận</th><th></th>
        </tr>
      </thead>
      <tbody>
<?php if (!$calls): ?>
        <tr><td colspan="<?= $admin ? 10 : 9 ?>" class="muted">Không có cuộc gọi phù hợp.</td></tr>
<?php endif; ?>
<?php foreach ($calls as $c): ?>
        <tr>
          <td><?= (int) $c['id'] ?></td>
          <td><?= e(fmt_dt($c['started_at'])) ?></td>
          <td><?= e(fmt_duration((int) $c['duration_sec'])) ?></td>
<?php if ($admin): ?><td><?= e($c['agent_name']) ?></td><?php endif; ?>
          <td><?= e($c['phone_masked'] ?? '—') ?></td>
          <td>
            <span class="pill pill-<?= e($c['risk_level']) ?>"><?= e(level_label($c['risk_level'])) ?> · <?= (int) $c['final_score'] ?></span>
            <?= (int) $c['synthetic_suspected'] ? '<span class="tag tag-audio">giọng?</span>' : '' ?>
          </td>
          <td><?= $c['analysis_mode'] === 'ai' ? 'AI' : 'Luật' ?> · <?= e($sourceLabels[$c['source']] ?? $c['source']) ?></td>
          <td><?= (int) $c['alert_count'] ?></td>
          <td><?= e($verdictLabels[$c['agent_verdict']] ?? $c['agent_verdict']) ?></td>
          <td><a class="btn btn-sm" href="history.php?id=<?= (int) $c['id'] ?>">Chi tiết</a></td>
        </tr>
<?php endforeach; ?>
      </tbody>
    </table>
  </div>
<?php if ($pages > 1): ?>
  <nav class="pagination" aria-label="Phân trang">
<?php if ($page > 1): ?><a class="btn btn-sm" href="<?= e($query(['page' => $page - 1])) ?>">← Trước</a><?php endif; ?>
<?php for ($p = max(1, $page - 3); $p <= min($pages, $page + 3); $p++): ?>
    <a class="btn btn-sm <?= $p === $page ? 'btn-primary' : '' ?>" href="<?= e($query(['page' => $p])) ?>"><?= $p ?></a>
<?php endfor; ?>
<?php if ($page < $pages): ?><a class="btn btn-sm" href="<?= e($query(['page' => $page + 1])) ?>">Sau →</a><?php endif; ?>
  </nav>
<?php endif; ?>
</section>
<?php require __DIR__ . '/includes/footer.php'; ?>
