<?php
/**
 * api/alerts.php – Xem và xử lý cảnh báo.
 *
 * GET  ?status=open|acknowledged|confirmed|false_positive|all&level=low|medium|high|all&limit=1..100
 * POST {"alert_id": 5, "action": "acknowledge|confirm|false_positive|reopen"} + X-CSRF-Token
 * Nhân viên chỉ xem/xử lý cảnh báo thuộc cuộc gọi của mình; admin xử lý được tất cả.
 */
declare(strict_types=1);

const VD_API = true;
require_once __DIR__ . '/../includes/auth.php';

require_method('GET', 'POST');
$user = api_require_login();
$pdo = db();

if ($_SERVER['REQUEST_METHOD'] === 'GET') {
    $status = $_GET['status'] ?? 'open';
    $level = $_GET['level'] ?? 'all';
    $limit = int_in_range($_GET['limit'] ?? 20, 1, 100);
    if (!in_array($status, ['open', 'acknowledged', 'confirmed', 'false_positive', 'all'], true)) {
        json_error('status không hợp lệ');
    }
    if ($level !== 'all' && valid_level($level) === null) {
        json_error('level không hợp lệ');
    }
    if ($limit === null) {
        json_error('limit phải trong khoảng 1–100');
    }

    $where = ['1 = 1'];
    $params = [];
    if ($status !== 'all') {
        $where[] = 'a.status = ?';
        $params[] = $status;
    }
    if ($level !== 'all') {
        $where[] = 'a.level = ?';
        $params[] = $level;
    }
    if (!is_admin($user)) {
        $where[] = 'c.agent_id = ?';
        $params[] = $user['id'];
    }

    $sql = 'SELECT a.id, a.created_at, a.level, a.score, a.source, a.message, a.status, a.handled_at,
                   c.id AS call_id, c.call_uuid, c.started_at, u.full_name AS agent_name,
                   sp.name AS pattern_name, ap.phone_masked AS caller_masked, h.full_name AS handled_by_name
            FROM alerts a
            JOIN calls c ON c.id = a.call_id
            JOIN users u ON u.id = c.agent_id
            LEFT JOIN scam_patterns sp ON sp.id = a.pattern_id
            LEFT JOIN attacker_profiles ap ON ap.id = c.attacker_profile_id
            LEFT JOIN users h ON h.id = a.handled_by
            WHERE ' . implode(' AND ', $where) . '
            ORDER BY a.created_at DESC, a.id DESC
            LIMIT ' . $limit;   // $limit đã ép kiểu int ở trên
    $st = $pdo->prepare($sql);
    $st->execute($params);
    $items = array_map(static function (array $r): array {
        $r['id'] = (int) $r['id'];
        $r['call_id'] = (int) $r['call_id'];
        $r['score'] = (int) $r['score'];
        return $r;
    }, $st->fetchAll());

    json_response(['ok' => true, 'items' => $items]);
}

/* ----------------------------------- POST --------------------------------- */
require_csrf();
$body = read_json_body(2048);
$alertId = int_in_range($body['alert_id'] ?? null, 1, PHP_INT_MAX);
$action = $body['action'] ?? '';
$map = [
    'acknowledge' => 'acknowledged',
    'confirm' => 'confirmed',
    'false_positive' => 'false_positive',
    'reopen' => 'open',
];
if ($alertId === null || !isset($map[$action])) {
    json_error('alert_id hoặc action không hợp lệ');
}

$st = $pdo->prepare('SELECT a.id, a.status, c.agent_id FROM alerts a JOIN calls c ON c.id = a.call_id WHERE a.id = ?');
$st->execute([$alertId]);
$alert = $st->fetch();
if (!$alert) {
    json_error('Không tìm thấy cảnh báo', 404);
}
if (!is_admin($user) && (int) $alert['agent_id'] !== $user['id']) {
    json_error('Bạn không có quyền xử lý cảnh báo này', 403);
}

$newStatus = $map[$action];
if ($newStatus === 'open') {
    $pdo->prepare("UPDATE alerts SET status = 'open', handled_by = NULL, handled_at = NULL WHERE id = ?")->execute([$alertId]);
} else {
    $pdo->prepare('UPDATE alerts SET status = ?, handled_by = ?, handled_at = NOW() WHERE id = ?')
        ->execute([$newStatus, $user['id'], $alertId]);
}
audit_log($user['id'], 'alert_update', 'alert', $alertId, ['from' => $alert['status'], 'to' => $newStatus]);

json_response(['ok' => true, 'alert_id' => $alertId, 'status' => $newStatus]);
