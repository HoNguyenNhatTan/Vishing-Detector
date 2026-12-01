<?php
/**
 * logout.php – Đăng xuất bằng POST + CSRF (tránh bị đăng xuất qua link giả).
 */
declare(strict_types=1);

require_once __DIR__ . '/includes/auth.php';

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') !== 'POST') {
    redirect('index.php');
}

require_csrf();
do_logout();

// Session mới chỉ để mang thông báo
session_start();
flash('ok', 'Bạn đã đăng xuất.');
redirect('login.php');
