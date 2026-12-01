<?php
/**
 * login.php – Đăng nhập (CSRF, khóa tạm sau 5 lần sai, thông báo lỗi chung chung).
 */
declare(strict_types=1);

require_once __DIR__ . '/includes/auth.php';

if (current_user()) {
    redirect('dashboard.php');
}

$error = '';
$username = '';

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
    require_csrf();
    $username = (string) ($_POST['username'] ?? '');
    $password = (string) ($_POST['password'] ?? '');
    $result = attempt_login($username, $password);
    if ($result['ok']) {
        redirect('dashboard.php');
    }
    $error = $result['error'] ?? 'Đăng nhập thất bại.';
    usleep(300000); // làm chậm brute-force một chút
}

$pageTitle = 'Đăng nhập';
$bareLayout = true;
require __DIR__ . '/includes/header.php';
?>
<div class="login-wrap">
  <div class="card login-card">
    <h1><span class="brand-dot" aria-hidden="true"></span> <?= e(cfg('app_name')) ?></h1>
    <p class="muted login-sub"><?= e(cfg('app_subtitle')) ?> – dành cho nhân viên trung tâm cuộc gọi.</p>
<?php foreach (take_flashes() as $f): ?>
    <div class="flash flash-<?= e($f['type']) ?>"><?= e($f['message']) ?></div>
<?php endforeach; ?>
<?php if ($error !== ''): ?>
    <div class="flash flash-error" role="alert"><?= e($error) ?></div>
<?php endif; ?>
    <form method="post" action="login.php" autocomplete="on">
      <?= csrf_field() ?>
      <div class="field">
        <label for="username">Tên đăng nhập</label>
        <input type="text" id="username" name="username" maxlength="50" required autofocus
               value="<?= e($username) ?>" autocomplete="username">
      </div>
      <div class="field">
        <label for="password">Mật khẩu</label>
        <input type="password" id="password" name="password" maxlength="200" required autocomplete="current-password">
      </div>
      <button type="submit" class="btn btn-primary btn-block">Đăng nhập</button>
    </form>
    <p class="login-note">Hệ thống chỉ phục vụ mục đích phòng thủ. Mọi thao tác được ghi nhật ký kiểm toán.</p>
  </div>
</div>
<?php require __DIR__ . '/includes/footer.php'; ?>
