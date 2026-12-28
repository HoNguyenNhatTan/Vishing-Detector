<?php
/**
 * config.php – Cấu hình chung của phần web PHP.
 *
 * KHÔNG ghi khóa bí mật thật vào file này. Chạy `py scripts\setup_secrets.py`
 * để sinh file includes/config.local.php (đã nằm trong .gitignore) chứa
 * AI_SHARED_SECRET và PHONE_PEPPER; file đó sẽ ghi đè các giá trị bên dưới.
 */
declare(strict_types=1);

if (!defined('VD_APP')) {
    http_response_code(403);
    exit('Forbidden');
}

$GLOBALS['VD_CONFIG'] = [
    'app_name' => 'VishGuard',
    'app_subtitle' => 'Phát hiện lừa đảo qua giọng nói',
    'timezone' => 'Asia/Ho_Chi_Minh',

    'db' => [
        'host' => '127.0.0.1',
        'port' => 3306,
        'name' => 'vishing_detector',
        'user' => 'root',        // XAMPP mặc định: root, mật khẩu rỗng
        'pass' => '',
        'charset' => 'utf8mb4',
    ],

    'ai' => [
        'http_url' => 'http://127.0.0.1:8000',
        'ws_url' => 'ws://127.0.0.1:8000/ws/stream',
        'shared_secret' => '',   // PHẢI giống AI_SHARED_SECRET trong ai_service/.env
        'token_ttl' => 300,      // token sống 5 phút
        'token_rate_per_min' => 30,
        'issuer' => 'vishing-web',
        'segment_seconds' => 4,  // độ dài mỗi đoạn gửi AI (3–5 giây)
    ],

    'security' => [
        'phone_pepper' => '',    // khóa bí mật để băm số điện thoại
        'max_login_fail' => 5,
        'lock_minutes' => 15,
        'session_idle_minutes' => 60,
        'cookie_secure' => false, // đặt true khi chạy HTTPS
    ],

    'privacy' => [
        'web_speech_default' => true, // demo: bật sẵn; dùng thật: đặt false
        'retention_days' => 90,
    ],

    'thresholds' => ['medium' => 40, 'high' => 70],

    'limits' => [
        'save_call_max_bytes' => 1048576, // 1 MB
        'max_segments' => 720,            // 720 đoạn x 5 giây = 1 giờ
        'max_transcript' => 2000,
        'max_reasons' => 10,
    ],
];

// Ghi đè bằng config.local.php (do scripts/setup_secrets.py sinh ra)
$vdLocal = __DIR__ . '/config.local.php';
if (is_file($vdLocal)) {
    $vdOverride = require $vdLocal;
    if (is_array($vdOverride)) {
        $GLOBALS['VD_CONFIG'] = array_replace_recursive($GLOBALS['VD_CONFIG'], $vdOverride);
    }
}

// Biến môi trường (tiện khi chạy thử bằng `php -S` với CSDL khác)
foreach (['VD_DB_NAME' => ['db', 'name'], 'VD_DB_USER' => ['db', 'user'], 'VD_DB_PASS' => ['db', 'pass']] as $vdEnv => $vdPath) {
    $vdVal = getenv($vdEnv);
    if ($vdVal !== false && $vdVal !== '') {
        $GLOBALS['VD_CONFIG'][$vdPath[0]][$vdPath[1]] = $vdVal;
    }
}

/**
 * Đọc cấu hình theo đường dẫn dạng "ai.http_url".
 */
function cfg(string $path, mixed $default = null): mixed
{
    $node = $GLOBALS['VD_CONFIG'];
    foreach (explode('.', $path) as $key) {
        if (!is_array($node) || !array_key_exists($key, $node)) {
            return $default;
        }
        $node = $node[$key];
    }
    return $node;
}
