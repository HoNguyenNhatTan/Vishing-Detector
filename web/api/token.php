<?php
/**
 * api/token.php – Cổng trung gian cấp token ngắn hạn để trình duyệt gọi Python.
 *
 * POST JSON {"call_uuid": "..."} + header X-CSRF-Token
 * -> {"ok":true,"token":"<JWT HS256>","expires_in":300,"ai_http":"...","ai_ws":"..."}
 *
 * Khóa ký (AI_SHARED_SECRET) chỉ nằm ở server PHP và Python, KHÔNG bao giờ
 * gửi xuống trình duyệt. Token gắn với user + call_uuid + phạm vi (scope).
 */
declare(strict_types=1);

const VD_API = true;
require_once __DIR__ . '/../includes/auth.php';

require_method('POST');
$user = api_require_login();
require_csrf();

$secret = (string) cfg('ai.shared_secret');
if (!secret_is_strong($secret)) {
    json_error('Chưa cấu hình AI_SHARED_SECRET (>= 32 ký tự). Chạy: py scripts\\setup_secrets.py', 500);
}

$body = read_json_body(4096);
$callUuid = $body['call_uuid'] ?? null;
if (!is_valid_uuid($callUuid)) {
    json_error('call_uuid không hợp lệ', 400);
}

// Giới hạn tần suất: tối đa N token/phút cho mỗi phiên đăng nhập
$now = time();
$times = array_values(array_filter(
    $_SESSION['token_times'] ?? [],
    static fn ($t) => is_int($t) && $t > $now - 60
));
if (count($times) >= (int) cfg('ai.token_rate_per_min', 30)) {
    json_error('Xin token quá nhiều lần, hãy chờ một chút', 429);
}
$times[] = $now;
$_SESSION['token_times'] = $times;

$ttl = (int) cfg('ai.token_ttl', 300);
$claims = [
    'iss' => (string) cfg('ai.issuer', 'vishing-web'),
    'sub' => (string) $user['id'],
    'role' => $user['role'],
    'call' => strtolower($callUuid),
    'scope' => 'analyze stream',
    'iat' => $now,
    'exp' => $now + $ttl,
    'jti' => bin2hex(random_bytes(8)),
];
$token = jwt_encode_hs256($claims, $secret);

audit_log($user['id'], 'token_issued', 'call', null, ['call_uuid' => strtolower($callUuid), 'exp' => $claims['exp']]);

json_response([
    'ok' => true,
    'token' => $token,
    'expires_in' => $ttl,
    'ai_http' => (string) cfg('ai.http_url'),
    'ai_ws' => (string) cfg('ai.ws_url'),
]);
