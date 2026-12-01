<?php
/**
 * api/stats.php – Thống kê xu hướng cho dashboard.
 *
 * GET ?range=day|week&from=YYYY-MM-DD&to=YYYY-MM-DD
 *   day : mặc định 30 ngày gần nhất
 *   week: mặc định 12 tuần gần nhất (tuần bắt đầu thứ Hai)
 * Nhân viên chỉ thấy cuộc gọi của mình; admin thấy toàn bộ.
 */
declare(strict_types=1);

const VD_API = true;
require_once __DIR__ . '/../includes/auth.php';

require_method('GET');
$user = api_require_login();

$range = $_GET['range'] ?? 'day';
if (!in_array($range, ['day', 'week'], true)) {
    json_error('range phải là day hoặc week');
}

$tz = new DateTimeZone((string) cfg('timezone'));
$today = new DateTimeImmutable('today', $tz);
$to = isset($_GET['to']) ? parse_ymd($_GET['to']) : $today;
if (!$to) {
    json_error('to không hợp lệ (YYYY-MM-DD)');
}
if (isset($_GET['from'])) {
    $from = parse_ymd($_GET['from']);
    if (!$from) {
        json_error('from không hợp lệ (YYYY-MM-DD)');
    }
} else {
    $from = $range === 'day' ? $to->modify('-29 days') : $to->modify('monday this week')->modify('-11 weeks');
}
if ($range === 'week') {
    $from = $from->modify('monday this week');
}
if ($from > $to) {
    json_error('from phải nhỏ hơn hoặc bằng to');
}
if ($to->diff($from)->days > 370) {
    json_error('Khoảng thời gian tối đa 370 ngày');
}

$fromStr = $from->format('Y-m-d 00:00:00');
$toExcl = $to->modify('+1 day')->format('Y-m-d 00:00:00');

// Phạm vi dữ liệu theo quyền
$scopeSql = '';
$scopeParams = [];
if (!is_admin($user)) {
    $scopeSql = ' AND c.agent_id = ?';
    $scopeParams[] = $user['id'];
}

$pdo = db();
$periodExpr = $range === 'day'
    ? 'DATE(c.started_at)'
    : 'DATE(DATE_SUB(c.started_at, INTERVAL WEEKDAY(c.started_at) DAY))';

/* --------------------------- Chuỗi theo thời gian ------------------------- */
$st = $pdo->prepare(
    "SELECT $periodExpr AS period,
            COUNT(*) AS total,
            SUM(c.risk_level = 'low') AS low,
            SUM(c.risk_level = 'medium') AS medium,
            SUM(c.risk_level = 'high') AS high,
            ROUND(AVG(c.final_score), 1) AS avg_score
     FROM calls c
     WHERE c.started_at >= ? AND c.started_at < ? $scopeSql
     GROUP BY period
     ORDER BY period"
);
$st->execute(array_merge([$fromStr, $toExcl], $scopeParams));
$rows = [];
foreach ($st->fetchAll() as $r) {
    $rows[(string) $r['period']] = $r;
}

// Điền 0 cho ngày/tuần không có cuộc gọi để biểu đồ liền mạch
$series = [];
$step = $range === 'day' ? '+1 day' : '+1 week';
for ($d = $from; $d <= $to; $d = $d->modify($step)) {
    $key = $d->format('Y-m-d');
    $r = $rows[$key] ?? null;
    $series[] = [
        'period' => $key,
        'label' => $range === 'day' ? $d->format('d/m') : 'Tuần ' . $d->format('d/m'),
        'total' => (int) ($r['total'] ?? 0),
        'low' => (int) ($r['low'] ?? 0),
        'medium' => (int) ($r['medium'] ?? 0),
        'high' => (int) ($r['high'] ?? 0),
        'avg_score' => $r ? (float) $r['avg_score'] : null,
    ];
}

/* ---------------------------------- Tổng ---------------------------------- */
$st = $pdo->prepare(
    "SELECT COUNT(*) AS total,
            SUM(c.risk_level = 'low') AS low,
            SUM(c.risk_level = 'medium') AS medium,
            SUM(c.risk_level = 'high') AS high,
            ROUND(AVG(c.final_score), 1) AS avg_score,
            SUM(c.synthetic_suspected = 1) AS synthetic,
            SUM(c.analysis_mode = 'ai') AS ai_mode,
            SUM(c.agent_verdict = 'scam') AS verdict_scam,
            SUM(c.agent_verdict = 'legit') AS verdict_legit
     FROM calls c
     WHERE c.started_at >= ? AND c.started_at < ? $scopeSql"
);
$st->execute(array_merge([$fromStr, $toExcl], $scopeParams));
$t = $st->fetch() ?: [];
$totals = [];
foreach (['total', 'low', 'medium', 'high', 'synthetic', 'ai_mode', 'verdict_scam', 'verdict_legit'] as $k) {
    $totals[$k] = (int) ($t[$k] ?? 0);
}
$totals['avg_score'] = isset($t['avg_score']) ? (float) $t['avg_score'] : null;

/* ----------------------- Cảnh báo: trạng thái + báo nhầm ------------------ */
$st = $pdo->prepare(
    "SELECT SUM(a.status = 'open') AS open_alerts,
            SUM(a.status = 'confirmed') AS confirmed,
            SUM(a.status = 'false_positive') AS false_positive,
            COUNT(*) AS total_alerts
     FROM alerts a JOIN calls c ON c.id = a.call_id
     WHERE c.started_at >= ? AND c.started_at < ? $scopeSql"
);
$st->execute(array_merge([$fromStr, $toExcl], $scopeParams));
$a = $st->fetch() ?: [];
$confirmed = (int) ($a['confirmed'] ?? 0);
$falsePositive = (int) ($a['false_positive'] ?? 0);
$totals['open_alerts'] = (int) ($a['open_alerts'] ?? 0);
$totals['total_alerts'] = (int) ($a['total_alerts'] ?? 0);
$totals['confirmed_alerts'] = $confirmed;
$totals['false_positive_alerts'] = $falsePositive;
// Tỉ lệ báo nhầm = báo nhầm / (đã xác nhận + báo nhầm) – chỉ tính cảnh báo đã được người xử lý
$fpRate = ($confirmed + $falsePositive) > 0 ? round($falsePositive / ($confirmed + $falsePositive), 3) : null;

/* --------------------------- Kịch bản xuất hiện nhiều --------------------- */
$st = $pdo->prepare(
    "SELECT sp.code, sp.name, sp.category, COUNT(*) AS cnt
     FROM alerts a
     JOIN calls c ON c.id = a.call_id
     JOIN scam_patterns sp ON sp.id = a.pattern_id
     WHERE c.started_at >= ? AND c.started_at < ? $scopeSql
     GROUP BY sp.id, sp.code, sp.name, sp.category
     ORDER BY cnt DESC
     LIMIT 8"
);
$st->execute(array_merge([$fromStr, $toExcl], $scopeParams));
$topPatterns = array_map(static fn ($r) => [
    'code' => $r['code'],
    'name' => $r['name'],
    'category' => $r['category'],
    'count' => (int) $r['cnt'],
], $st->fetchAll());

json_response([
    'ok' => true,
    'range' => $range,
    'from' => $from->format('Y-m-d'),
    'to' => $to->format('Y-m-d'),
    'scope' => is_admin($user) ? 'all' : 'mine',
    'series' => $series,
    'totals' => $totals,
    'top_patterns' => $topPatterns,
    'false_positive_rate' => $fpRate,
]);
