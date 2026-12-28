<?php
/**
 * create_user.php – Tạo tài khoản mới hoặc đặt lại mật khẩu (chạy bằng dòng lệnh).
 *
 *   C:\xampp\php\php.exe scripts\create_user.php <username> "<Họ tên>" <admin|agent>
 *   C:\xampp\php\php.exe scripts\create_user.php --reset <username>
 *
 * Mật khẩu được nhập từ bàn phím (không đặt trên dòng lệnh để khỏi lưu trong lịch sử).
 */
declare(strict_types=1);

if (PHP_SAPI !== 'cli') {
    http_response_code(403);
    exit('Chỉ chạy bằng dòng lệnh.');
}

define('VD_APP', true);
require __DIR__ . '/../web/includes/config.php';
require __DIR__ . '/../web/includes/helpers.php';
require __DIR__ . '/../web/includes/db.php';

function ask_password(): string
{
    echo 'Nhập mật khẩu (>= 10 ký tự, có chữ hoa, chữ thường, số): ';
    $p1 = trim((string) fgets(STDIN));
    echo 'Nhập lại mật khẩu: ';
    $p2 = trim((string) fgets(STDIN));
    if ($p1 !== $p2) {
        fwrite(STDERR, "Hai lần nhập không khớp.\n");
        exit(1);
    }
    if (strlen($p1) < 10 || !preg_match('/[A-Z]/', $p1) || !preg_match('/[a-z]/', $p1) || !preg_match('/\d/', $p1)) {
        fwrite(STDERR, "Mật khẩu quá yếu.\n");
        exit(1);
    }
    return $p1;
}

$args = array_slice($argv, 1);
if (count($args) === 2 && $args[0] === '--reset') {
    $username = $args[1];
    $st = db()->prepare('SELECT id FROM users WHERE username = ?');
    $st->execute([$username]);
    $id = $st->fetchColumn();
    if ($id === false) {
        fwrite(STDERR, "Không có tài khoản '$username'.\n");
        exit(1);
    }
    $hash = password_hash(ask_password(), PASSWORD_DEFAULT);
    db()->prepare('UPDATE users SET password_hash = ?, failed_logins = 0, locked_until = NULL WHERE id = ?')
        ->execute([$hash, $id]);
    echo "Đã đặt lại mật khẩu cho '$username'.\n";
    exit(0);
}

if (count($args) !== 3 || !in_array($args[2], ['admin', 'agent'], true)) {
    echo "Cách dùng:\n";
    echo "  php scripts\\create_user.php <username> \"<Họ tên>\" <admin|agent>\n";
    echo "  php scripts\\create_user.php --reset <username>\n";
    exit(1);
}

[$username, $fullName, $role] = $args;
if (!preg_match('/^[A-Za-z0-9_.\-]{3,50}$/', $username)) {
    fwrite(STDERR, "Username chỉ gồm chữ, số, _ . - (3–50 ký tự).\n");
    exit(1);
}
$hash = password_hash(ask_password(), PASSWORD_DEFAULT);
try {
    db()->prepare('INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)')
        ->execute([$username, $hash, mb_substr($fullName, 0, 100), $role]);
} catch (PDOException $e) {
    fwrite(STDERR, "Không tạo được tài khoản (có thể đã tồn tại): " . $e->getMessage() . "\n");
    exit(1);
}
echo "Đã tạo tài khoản '$username' ($role).\n";
