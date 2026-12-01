<?php
/**
 * index.php – Điều hướng: chưa đăng nhập -> login.php, đã đăng nhập -> dashboard.php
 */
declare(strict_types=1);

require_once __DIR__ . '/includes/auth.php';

redirect(current_user() ? 'dashboard.php' : 'login.php');
