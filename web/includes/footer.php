<?php
/**
 * footer.php – Phần cuối trang dùng chung.
 * Biến tùy chọn: $pageScripts (mảng đường dẫn JS nạp ở cuối trang).
 */
declare(strict_types=1);

if (!defined('VD_APP')) {
    http_response_code(403);
    exit('Forbidden');
}

$pageScripts = $pageScripts ?? [];
$bareLayout = $bareLayout ?? false;
?>
<?php if (!$bareLayout): ?>
</main>
<footer class="footer">
  VishGuard – công cụ <b>hỗ trợ</b> nhân viên phát hiện lừa đảo qua giọng nói (vishing), chỉ phục vụ mục đích phòng thủ.
  Quyết định cuối cùng luôn thuộc về con người. Dữ liệu cá nhân được xử lý theo Nghị định 13/2023/NĐ-CP.
</footer>
<?php endif; ?>
<?php foreach ($pageScripts as $vdScript): ?>
<script src="<?= e($vdScript) ?>" defer></script>
<?php endforeach; ?>
</body>
</html>
