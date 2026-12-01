<?php
/**
 * header.php – Phần đầu trang dùng chung.
 * Biến tùy chọn trước khi include:
 *   $pageTitle (string), $activeNav (string), $useChart (bool),
 *   $metaConfig (array tên => giá trị, in thành <meta> cho JS đọc),
 *   $bareLayout (bool, true = không có thanh điều hướng, dùng cho login)
 */
declare(strict_types=1);

if (!defined('VD_APP')) {
    http_response_code(403);
    exit('Forbidden');
}

$pageTitle = $pageTitle ?? 'VishGuard';
$activeNav = $activeNav ?? '';
$useChart = $useChart ?? false;
$metaConfig = $metaConfig ?? [];
$bareLayout = $bareLayout ?? false;
$vdUser = current_user();
$vdNav = [
    'dashboard' => ['dashboard.php', 'Tổng quan'],
    'live' => ['live.php', 'Giám sát cuộc gọi'],
    'history' => ['history.php', 'Lịch sử'],
];
?><!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="csrf-token" content="<?= e(csrf_token()) ?>">
<?php foreach ($metaConfig as $vdName => $vdValue): ?>
  <meta name="<?= e($vdName) ?>" content="<?= e($vdValue) ?>">
<?php endforeach; ?>
  <title><?= e($pageTitle) ?> · <?= e(cfg('app_name')) ?></title>
  <link rel="stylesheet" href="assets/css/style.css">
<?php if ($useChart): ?>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js" defer></script>
<?php endif; ?>
</head>
<body>
<?php if (!$bareLayout): ?>
<header class="topbar">
  <a class="brand" href="index.php"><span class="brand-dot" aria-hidden="true"></span><?= e(cfg('app_name')) ?>
    <small class="muted">· <?= e(cfg('app_subtitle')) ?></small></a>
  <nav class="nav" aria-label="Điều hướng chính">
<?php foreach ($vdNav as $vdKey => [$vdHref, $vdLabel]): ?>
    <a href="<?= e($vdHref) ?>" class="<?= $vdKey === $activeNav ? 'active' : '' ?>"><?= e($vdLabel) ?></a>
<?php endforeach; ?>
  </nav>
<?php if ($vdUser): ?>
  <div class="userbox">
    <span><?= e($vdUser['full_name']) ?></span>
    <span class="role"><?= $vdUser['role'] === 'admin' ? 'Quản trị' : 'Nhân viên' ?></span>
    <form method="post" action="logout.php" class="inline-form">
      <?= csrf_field() ?>
      <button type="submit" class="btn btn-sm">Đăng xuất</button>
    </form>
  </div>
<?php endif; ?>
</header>
<main class="container">
<?php foreach (take_flashes() as $vdFlash): ?>
  <div class="flash flash-<?= e($vdFlash['type']) ?>"><?= e($vdFlash['message']) ?></div>
<?php endforeach; ?>
<?php endif; ?>
