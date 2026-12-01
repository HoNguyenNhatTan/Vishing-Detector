<?php
/**
 * db.php – Kết nối MySQL bằng PDO (prepared statements thật, không giả lập).
 */
declare(strict_types=1);

if (!defined('VD_APP')) {
    http_response_code(403);
    exit('Forbidden');
}

/**
 * Trả về kết nối PDO dùng chung trong một request.
 * Lỗi kết nối: ghi log phía server, không lộ thông tin cấu hình ra trình duyệt.
 */
function db(): PDO
{
    static $pdo = null;
    if ($pdo instanceof PDO) {
        return $pdo;
    }

    $dsn = sprintf(
        'mysql:host=%s;port=%d;dbname=%s;charset=%s',
        cfg('db.host'),
        (int) cfg('db.port'),
        cfg('db.name'),
        cfg('db.charset', 'utf8mb4')
    );

    try {
        $pdo = new PDO($dsn, (string) cfg('db.user'), (string) cfg('db.pass'), [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
            PDO::ATTR_EMULATE_PREPARES => false,   // prepared statement thật ở phía MySQL
            PDO::ATTR_STRINGIFY_FETCHES => false,
        ]);
        // Lưu và đọc thời gian theo giờ Việt Nam
        $pdo->exec("SET time_zone = '+07:00'");
    } catch (PDOException $e) {
        error_log('[VishGuard] Lỗi kết nối CSDL: ' . $e->getMessage());
        if (is_api_request()) {
            json_error('Không kết nối được cơ sở dữ liệu. Kiểm tra MySQL trong XAMPP.', 503);
        }
        http_response_code(503);
        echo '<!doctype html><meta charset="utf-8"><title>Lỗi CSDL</title>'
            . '<p style="font-family:sans-serif">Không kết nối được cơ sở dữ liệu. '
            . 'Hãy bật MySQL trong XAMPP Control Panel và import database/schema.sql, database/seed.sql.</p>';
        exit;
    }
    return $pdo;
}
