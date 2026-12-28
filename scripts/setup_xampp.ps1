# =========================================================================
# setup_xampp.ps1 – Cài phần web vào XAMPP:
#   1) Tạo junction C:\xampp\htdocs\vishing -> <dự án>\web
#   2) Import database\schema.sql và database\seed.sql vào MySQL
# Chạy trong PowerShell (MySQL của XAMPP phải đang bật):
#   powershell -ExecutionPolicy Bypass -File scripts\setup_xampp.ps1
# Tham số: -XamppDir C:\xampp  -DbUser root  -SkipDb  -SkipSeed
# =========================================================================
param(
    [string]$XamppDir = 'C:\xampp',
    [string]$DbUser = 'root',
    [switch]$SkipDb,
    [switch]$SkipSeed
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$webDir = Join-Path $root 'web'
$link = Join-Path $XamppDir 'htdocs\vishing'
$mysql = Join-Path $XamppDir 'mysql\bin\mysql.exe'

Write-Host "== VishGuard: cài đặt XAMPP ==" -ForegroundColor Cyan

# 1) Junction (không cần quyền admin, khác với symbolic link)
if (Test-Path $link) {
    $item = Get-Item $link -Force
    if ($item.LinkType -eq 'Junction' -and $item.Target -contains $webDir) {
        Write-Host "Junction đã có: $link -> $webDir"
    } else {
        Write-Warning "$link đã tồn tại nhưng không trỏ tới $webDir. Hãy tự kiểm tra/xóa rồi chạy lại."
    }
} else {
    New-Item -ItemType Junction -Path $link -Target $webDir | Out-Null
    Write-Host "Đã tạo junction: $link -> $webDir" -ForegroundColor Green
}

# 2) Import CSDL
if (-not $SkipDb) {
    if (-not (Test-Path $mysql)) { throw "Không thấy $mysql – kiểm tra đường dẫn XAMPP." }
    $schema = Join-Path $root 'database\schema.sql'
    $seed = Join-Path $root 'database\seed.sql'
    # Dùng cmd để chuyển hướng file nguyên byte (PowerShell 5.1 pipe sẽ làm hỏng tiếng Việt)
    Write-Host "Import schema.sql (XÓA bảng cũ nếu có)…"
    cmd /c "`"$mysql`" --default-character-set=utf8mb4 -u $DbUser < `"$schema`""
    if ($LASTEXITCODE -ne 0) { throw "Import schema.sql thất bại (MySQL đã bật chưa? mật khẩu root?)" }
    if (-not $SkipSeed) {
        Write-Host "Import seed.sql (dữ liệu mẫu)…"
        cmd /c "`"$mysql`" --default-character-set=utf8mb4 -u $DbUser < `"$seed`""
        if ($LASTEXITCODE -ne 0) { throw "Import seed.sql thất bại" }
    }
    Write-Host "Đã import CSDL vishing_detector." -ForegroundColor Green
}

Write-Host ""
Write-Host "Mở trình duyệt: http://localhost/vishing/  (tài khoản demo: admin / Admin@123 – đổi ngay!)" -ForegroundColor Yellow
