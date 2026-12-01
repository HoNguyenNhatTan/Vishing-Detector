<?php
/**
 * helpers.php – Hàm tiện ích dùng chung: chống XSS, CSRF, trả JSON,
 * kiểm tra đầu vào, che thông tin cá nhân (PII), ghi nhật ký kiểm toán.
 */
declare(strict_types=1);

if (!defined('VD_APP')) {
    http_response_code(403);
    exit('Forbidden');
}

const VD_LEVELS = ['low', 'medium', 'high'];
const VD_LEVEL_LABELS = ['low' => 'Thấp', 'medium' => 'Trung bình', 'high' => 'Cao'];

/* ------------------------------ Chống XSS -------------------------------- */

/** Escape mọi dữ liệu trước khi in ra HTML. */
function e(mixed $value): string
{
    return htmlspecialchars((string) $value, ENT_QUOTES | ENT_SUBSTITUTE | ENT_HTML5, 'UTF-8');
}

/* ---------------------------- Header bảo mật ------------------------------ */

function send_security_headers(): void
{
    if (headers_sent()) {
        return;
    }
    $connect = ["'self'"];
    foreach ([cfg('ai.http_url'), cfg('ai.ws_url')] as $url) {
        $parts = parse_url((string) $url);
        if (!empty($parts['scheme']) && !empty($parts['host'])) {
            $connect[] = $parts['scheme'] . '://' . $parts['host'] . (isset($parts['port']) ? ':' . $parts['port'] : '');
        }
    }
    $csp = implode('; ', [
        "default-src 'self'",
        "script-src 'self' https://cdn.jsdelivr.net",
        "style-src 'self'",
        "img-src 'self' data:",
        "media-src 'self' blob:",
        "worker-src 'self' blob:",
        'connect-src ' . implode(' ', array_unique($connect)),
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]);
    header('Content-Security-Policy: ' . $csp);
    header('X-Content-Type-Options: nosniff');
    header('X-Frame-Options: DENY');
    header('Referrer-Policy: same-origin');
    header('Permissions-Policy: microphone=(self), camera=(), geolocation=()');
}

/* ---------------------------------- JSON ---------------------------------- */

function is_api_request(): bool
{
    return defined('VD_API');
}

function json_response(array $data, int $status = 200): never
{
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}

function json_error(string $message, int $status = 400, array $extra = []): never
{
    json_response(['ok' => false, 'error' => $message] + $extra, $status);
}

function require_method(string ...$methods): void
{
    $method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
    if (!in_array($method, $methods, true)) {
        header('Allow: ' . implode(', ', $methods));
        json_error('Phương thức không được hỗ trợ', 405);
    }
}

/** Đọc body JSON có giới hạn kích thước. */
function read_json_body(int $maxBytes): array
{
    $len = (int) ($_SERVER['CONTENT_LENGTH'] ?? 0);
    if ($len > $maxBytes) {
        json_error('Dữ liệu gửi lên quá lớn', 413);
    }
    $ct = strtolower((string) ($_SERVER['CONTENT_TYPE'] ?? ''));
    if (!str_starts_with($ct, 'application/json')) {
        json_error('Content-Type phải là application/json', 415);
    }
    $raw = file_get_contents('php://input', false, null, 0, $maxBytes + 1);
    if ($raw === false || strlen($raw) > $maxBytes) {
        json_error('Dữ liệu gửi lên quá lớn', 413);
    }
    try {
        $data = json_decode($raw, true, 32, JSON_THROW_ON_ERROR);
    } catch (JsonException) {
        json_error('JSON không hợp lệ', 400);
    }
    if (!is_array($data)) {
        json_error('JSON phải là một object', 400);
    }
    return $data;
}

/* ---------------------------------- CSRF ---------------------------------- */

function csrf_token(): string
{
    if (empty($_SESSION['csrf'])) {
        $_SESSION['csrf'] = bin2hex(random_bytes(32));
    }
    return $_SESSION['csrf'];
}

function csrf_field(): string
{
    return '<input type="hidden" name="_csrf" value="' . e(csrf_token()) . '">';
}

function csrf_valid(mixed $token): bool
{
    return is_string($token) && !empty($_SESSION['csrf']) && hash_equals($_SESSION['csrf'], $token);
}

/** Kiểm tra cùng nguồn gốc (Origin) – lớp phòng thủ thêm cho CSRF. */
function same_origin_ok(): bool
{
    $origin = $_SERVER['HTTP_ORIGIN'] ?? null;
    if ($origin === null || $origin === '' || $origin === 'null') {
        return $origin !== 'null';
    }
    $o = parse_url($origin);
    if (!$o || empty($o['host'])) {
        return false;
    }
    $originHost = strtolower($o['host'] . (isset($o['port']) ? ':' . $o['port'] : ''));
    $host = strtolower((string) ($_SERVER['HTTP_HOST'] ?? ''));
    return $originHost === $host;
}

function require_csrf(): void
{
    $token = $_SERVER['HTTP_X_CSRF_TOKEN'] ?? ($_POST['_csrf'] ?? null);
    if (!csrf_valid($token) || !same_origin_ok()) {
        if (is_api_request()) {
            json_error('CSRF token không hợp lệ. Hãy tải lại trang.', 403);
        }
        http_response_code(403);
        exit('Yêu cầu không hợp lệ (CSRF). Hãy tải lại trang và thử lại.');
    }
}

/* ---------------------------- Điều hướng/flash ---------------------------- */

function redirect(string $url): never
{
    header('Location: ' . $url);
    exit;
}

function flash(string $type, string $message): void
{
    $_SESSION['flash'][] = ['type' => $type, 'message' => $message];
}

function take_flashes(): array
{
    $list = $_SESSION['flash'] ?? [];
    unset($_SESSION['flash']);
    return $list;
}

/* ------------------------------ Kiểm tra dữ liệu -------------------------- */

function is_valid_uuid(mixed $s): bool
{
    return is_string($s) && preg_match('/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i', $s) === 1;
}

function int_in_range(mixed $v, int $min, int $max): ?int
{
    if (is_bool($v) || $v === null || $v === '') {
        return null;
    }
    if (is_int($v)) {
        $i = $v;
    } elseif (is_float($v) && floor($v) === $v) {
        $i = (int) $v;
    } elseif (is_string($v) && preg_match('/^-?\d+$/', $v)) {
        $i = (int) $v;
    } else {
        return null;
    }
    return ($i < $min || $i > $max) ? null : $i;
}

function valid_level(mixed $v): ?string
{
    return (is_string($v) && in_array($v, VD_LEVELS, true)) ? $v : null;
}

function level_rank(string $level): int
{
    $i = array_search($level, VD_LEVELS, true);
    return $i === false ? 0 : (int) $i;
}

function level_label(string $level): string
{
    return VD_LEVEL_LABELS[$level] ?? $level;
}

/** Nhận chuỗi ISO 8601 (có múi giờ) từ trình duyệt, đổi sang giờ của hệ thống. */
function parse_client_datetime(mixed $value): ?DateTimeImmutable
{
    if (!is_string($value) || strlen($value) > 40) {
        return null;
    }
    try {
        $dt = new DateTimeImmutable($value);
    } catch (Exception) {
        return null;
    }
    $dt = $dt->setTimezone(new DateTimeZone((string) cfg('timezone')));
    $now = new DateTimeImmutable('now', new DateTimeZone((string) cfg('timezone')));
    // chặn thời gian vô lý: tương lai > 1 ngày hoặc cũ hơn 1 năm
    if ($dt > $now->modify('+1 day') || $dt < $now->modify('-1 year')) {
        return null;
    }
    return $dt;
}

function parse_ymd(mixed $value): ?DateTimeImmutable
{
    if (!is_string($value) || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $value)) {
        return null;
    }
    $dt = DateTimeImmutable::createFromFormat('!Y-m-d', $value, new DateTimeZone((string) cfg('timezone')));
    return ($dt && $dt->format('Y-m-d') === $value) ? $dt : null;
}

function fmt_dt(?string $mysqlDateTime, string $format = 'd/m/Y H:i'): string
{
    if (!$mysqlDateTime) {
        return '—';
    }
    $dt = DateTimeImmutable::createFromFormat('Y-m-d H:i:s', $mysqlDateTime);
    return $dt ? $dt->format($format) : $mysqlDateTime;
}

function fmt_duration(int $seconds): string
{
    return sprintf('%02d:%02d', intdiv($seconds, 60), $seconds % 60);
}

/* ------------------------- Che thông tin cá nhân (PII) -------------------- */

/**
 * Che email, số thẻ, số điện thoại, CCCD, dãy số dài (OTP/số tài khoản) và
 * dãy số đọc bằng chữ. Bản Python tương ứng: ai_service/security.py.
 */
function mask_pii(string $text): string
{
    $nb = '(?<![\p{L}\p{N}])';   // ranh giới trái (không dùng \b vì tiếng Việt có dấu)
    $na = '(?![\p{L}\p{N}])';    // ranh giới phải
    $digitWords = 'không|một|mốt|hai|ba|bốn|tư|năm|lăm|sáu|bảy|tám|chín';

    $rules = [
        '/[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}/u' => '[EMAIL]',
        '/(?<!\d)(?:\d[ \-]?){12,18}\d(?!\d)/u' => '[SỐ_THẺ]',
        '/(?<!\d)(?:\+?84|0)(?:[ .\-]?\d){8,10}(?!\d)/u' => '[SĐT]',
        '/(?<!\d)\d{12}(?!\d)/u' => '[CCCD]',
        '/(?<!\d)\d(?:[ .\-]?\d){3,}(?!\d)/u' => '[SỐ]',
        '/' . $nb . '(?:(?:' . $digitWords . ')\s+){3,}(?:' . $digitWords . ')' . $na . '/iu' => '[DÃY_SỐ]',
    ];
    foreach ($rules as $pattern => $replacement) {
        $out = preg_replace($pattern, $replacement, $text);
        if ($out !== null) {
            $text = $out;
        }
    }
    return $text;
}

function normalize_phone(string $raw): ?string
{
    $raw = trim($raw);
    $digits = preg_replace('/\D+/', '', $raw) ?? '';
    if (str_starts_with($raw, '+84') || (str_starts_with($digits, '84') && strlen($digits) === 11)) {
        $digits = '0' . substr($digits, 2);
    }
    $len = strlen($digits);
    return ($len < 6 || $len > 15) ? null : $digits;
}

function hash_phone(string $normalized): string
{
    return hash_hmac('sha256', $normalized, (string) cfg('security.phone_pepper'));
}

function mask_phone(string $normalized): string
{
    $len = strlen($normalized);
    if ($len <= 6) {
        return str_repeat('*', max(0, $len - 2)) . substr($normalized, -2);
    }
    return substr($normalized, 0, 3) . str_repeat('*', $len - 6) . substr($normalized, -3);
}

/* ------------------------------- Token cho AI ----------------------------- */

function b64url_encode(string $bin): string
{
    return rtrim(strtr(base64_encode($bin), '+/', '-_'), '=');
}

/** Tạo JWT HS256 tối giản (Python kiểm tra bằng ai_service/security.py). */
function jwt_encode_hs256(array $claims, string $secret): string
{
    $header = b64url_encode((string) json_encode(['alg' => 'HS256', 'typ' => 'JWT']));
    $payload = b64url_encode((string) json_encode($claims, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE));
    $signature = b64url_encode(hash_hmac('sha256', $header . '.' . $payload, $secret, true));
    return $header . '.' . $payload . '.' . $signature;
}

function secret_is_strong(string $secret): bool
{
    return strlen($secret) >= 32 && stripos($secret, 'change') === false;
}

/* ------------------------------ Nhật ký kiểm toán ------------------------- */

function client_ip(): string
{
    // Không tin X-Forwarded-For vì người dùng tự đặt được header này
    return substr((string) ($_SERVER['REMOTE_ADDR'] ?? '0.0.0.0'), 0, 45);
}

function audit_log(?int $userId, string $action, ?string $targetType = null, ?int $targetId = null, array $details = []): void
{
    try {
        $st = db()->prepare(
            'INSERT INTO audit_logs (user_id, action, target_type, target_id, ip_address, user_agent, details)
             VALUES (?, ?, ?, ?, ?, ?, ?)'
        );
        $st->execute([
            $userId,
            substr($action, 0, 50),
            $targetType,
            $targetId,
            client_ip(),
            mb_substr((string) ($_SERVER['HTTP_USER_AGENT'] ?? ''), 0, 255),
            $details ? json_encode($details, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) : null,
        ]);
    } catch (Throwable $e) {
        error_log('[VishGuard] Không ghi được audit log: ' . $e->getMessage());
    }
}
