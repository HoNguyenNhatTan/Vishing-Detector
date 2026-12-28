# =============================================================================
# run_ai.ps1 – Khởi động dịch vụ AI (FastAPI) ở http://127.0.0.1:8000
#   powershell -ExecutionPolicy Bypass -File scripts\run_ai.ps1
# Lần đầu chạy, faster-whisper tải mô hình "small" (~480 MB) từ Hugging Face.
# =============================================================================
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$aiDir = Join-Path $root 'ai_service'
$py = Join-Path $aiDir '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    throw "Chưa có venv. Chạy: py -3.13 -m venv ai_service\.venv ; ai_service\.venv\Scripts\python.exe -m pip install -r ai_service\requirements.txt"
}
if (-not (Test-Path (Join-Path $aiDir '.env'))) {
    throw "Chưa có ai_service\.env. Chạy: py scripts\setup_secrets.py"
}
Set-Location $aiDir
& $py -m uvicorn main:app --host 127.0.0.1 --port 8000
