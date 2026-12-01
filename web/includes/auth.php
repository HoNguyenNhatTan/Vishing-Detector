<?php
/**
 * auth.php – Khởi động ứng dụng (config, CSDL, session, header bảo mật) và
 * các hàm xác thực/phân quyền. Mọi trang và API đều require file này đầu tiên.
 */
declare(strict_types=1);

if (!defined('VD_APP')) {
    define('VD_APP', true);
}

require_once __DIR__ . '/config.php';
require_once __DIR__ . '/helpers.php';
require_once __DIR__ . '/db.php';

date_default_timezone_set((string) cfg('timezone'));

/* ------------------------------ Session an toàn --------------------------- */
if (session_status() !== PHP_SESSION_ACTIVE) {
    ini_set('session.use_strict_mode', '1');
    ini_set('session.use_only_cookies', '1');
    session_name('VDSESSID');
    session_set_cookie_params([
        'lifetime' => 0,
        'path' => '/',
        'secure' => (bool) cfg('security.cookie_secure'),
        'httponly' => true,      // JS không đọc được cookie phiên
        'samesite' => 'Strict',  // chặn gửi cookie từ trang khác (CSRF)
    ]);
    session_start();
}

send_security_headers();

// Hết phiên khi không hoạt động quá lâu
$vdIdle = (int) cfg('security.session_idle_minutes', 60) * 60;
if (isset($_SESSION['last_seen']) && time() - (int) $_SESSION['last_seen'] > $vdIdle) {
    $_SESSION = [];
    session_regenerate_id(true);
    flash('info', 'Phiên làm việc đã hết hạn, vui lòng đăng nhập lại.');
}
$_SESSION['last_seen'] = time();

/* ------------------------------- Người dùng ------------------------------- */

/**
 * Người dùng hiện tại (đọc lại từ CSDL mỗi request để tài khoản bị khóa/vô
 * hiệu hóa bị đăng xuất ngay).
 */
function current_user(): ?array
{
    static $cached = false;
    if ($cached !== false) {
        return $cached;
    }
    $cached = null;
    $uid = $_SESSION['uid'] ?? null;
    if (!is_int($uid)) {
        return null;
    }
    $st = db()->prepare('SELECT id, username, full_name, role, is_active FROM users WHERE id = ?');
    $st->execute([$uid]);
    $row = $st->fetch();
    if (!$row || (int) $row['is_active'] !== 1) {
        unset($_SESSION['uid']);
        return null;
    }
    $row['id'] = (int) $row['id'];
    $cached = $row;
    return $cached;
}

function is_admin(?array $user = null): bool
{
    $user ??= current_user();
    return $user !== null && $user['role'] === 'admin';
}

/** Trang HTML: chưa đăng nhập thì chuyển về login.php */
function require_login(): array
{
    $user = current_user();
    if ($user === null) {
        redirect('login.php');
    }
    return $user;
}

function require_admin(): array
{
    $user = require_login();
    if (!is_admin($user)) {
        http_response_code(403);
        exit('Bạn không có quyền truy cập trang này.');
    }
    return $user;
}

/** API: chưa đăng nhập thì trả JSON 401 */
function api_require_login(): array
{
    $user = current_user();
    if ($user === null) {
        json_error('Chưa đăng nhập hoặc phiên đã hết hạn', 401);
    }
    return $user;
}

/* ------------------------------ Đăng nhập/xuất ---------------------------- */

/**
 * Kiểm tra đăng nhập, có khóa tạm sau nhiều lần sai.
 * Luôn trả thông báo chung chung để không lộ tài khoản nào tồn tại.
 *
 * @return array{ok: bool, error?: string}
 */
function attempt_login(string $username, string $password): array
{
    $generic = 'Sai tên đăng nhập hoặc mật khẩu, hoặc tài khoản đang bị tạm khóa.';
    $username = trim($username);
    if ($username === '' || $password === '' || mb_strlen($username) > 50 || strlen($password) > 200) {
        return ['ok' => false, 'error' => $generic];
    }

    $pdo = db();
    $st = $pdo->prepare('SELECT id, password_hash, is_active, failed_logins, locked_until FROM users WHERE username = ?');
    $st->execute([$username]);
    $user = $st->fetch();

    if (!$user) {
        // So sánh với hash giả để thời gian phản hồi giống nhau (chống dò tài khoản)
        password_verify($password, '$2y$10$abcdefghijklmnopqrstuuJ2y0Gq0b3Qw7l3uQz6Yk0m7oQe9vG6y');
        audit_log(null, 'login_fail', 'user', null, ['username' => mb_substr($username, 0, 50)]);
        return ['ok' => false, 'error' => $generic];
    }

    $uid = (int) $user['id'];
    if ($user['locked_until'] !== null && strtotime((string) $user['locked_until']) > time()) {
        audit_log($uid, 'login_locked', 'user', $uid);
        return ['ok' => false, 'error' => $generic];
    }

    if ((int) $user['is_active'] !== 1 || !password_verify($password, (string) $user['password_hash'])) {
        $fails = (int) $user['failed_logins'] + 1;
        if ($fails >= (int) cfg('security.max_login_fail', 5)) {
            $pdo->prepare('UPDATE users SET failed_logins = 0, locked_until = DATE_ADD(NOW(), INTERVAL ? MINUTE) WHERE id = ?')
                ->execute([(int) cfg('security.lock_minutes', 15), $uid]);
            audit_log($uid, 'account_locked', 'user', $uid);
        } else {
            $pdo->prepare('UPDATE users SET failed_logins = ? WHERE id = ?')->execute([$fails, $uid]);
        }
        audit_log($uid, 'login_fail', 'user', $uid);
        return ['ok' => false, 'error' => $generic];
    }

    // Thành công: nâng cấp hash nếu thuật toán mặc định thay đổi
    if (password_needs_rehash((string) $user['password_hash'], PASSWORD_DEFAULT)) {
        $pdo->prepare('UPDATE users SET password_hash = ? WHERE id = ?')
            ->execute([password_hash($password, PASSWORD_DEFAULT), $uid]);
    }
    $pdo->prepare('UPDATE users SET failed_logins = 0, locked_until = NULL, last_login_at = NOW() WHERE id = ?')
        ->execute([$uid]);

    session_regenerate_id(true);           // chống session fixation
    $_SESSION['uid'] = $uid;
    $_SESSION['csrf'] = bin2hex(random_bytes(32));
    $_SESSION['token_times'] = [];
    audit_log($uid, 'login_ok', 'user', $uid);
    return ['ok' => true];
}

function do_logout(): void
{
    $user = current_user();
    if ($user) {
        audit_log($user['id'], 'logout', 'user', $user['id']);
    }
    $_SESSION = [];
    if (ini_get('session.use_cookies')) {
        $p = session_get_cookie_params();
        setcookie(session_name(), '', [
            'expires' => time() - 42000,
            'path' => $p['path'],
            'secure' => $p['secure'],
            'httponly' => $p['httponly'],
            'samesite' => $p['samesite'] ?? 'Strict',
        ]);
    }
    session_destroy();
}
