# The Clue API 서버 시작(관리자 테스트용). Cloudflare Tunnel 로만 밖에서 접근하도록 127.0.0.1 에만 엽니다.
#   powershell -ExecutionPolicy Bypass -File start_server.ps1
# 1) Ollama(무료 모델 qwen2.5:14b)가 꺼져 있으면 켭니다.
# 2) 파인튜닝용으로 만든 가상환경의 파이썬으로 uvicorn 을 실행합니다(.env.local 은 서버가 직접 읽음).
$ErrorActionPreference = "Stop"
$server = $PSScriptRoot
$python = Join-Path $server "..\..\the-clue-finetune\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }  # 가상환경이 없으면 시스템 파이썬

function Test-Ollama {
    try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/version" -TimeoutSec 3 | Out-Null; return $true } catch { return $false }
}

if (-not (Test-Ollama)) {
    $ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (-not (Test-Path $ollama)) { $ollama = "ollama" }
    Write-Host "Ollama 를 켭니다..."
    Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Hidden
    for ($i = 0; $i -lt 30 -and -not (Test-Ollama); $i++) { Start-Sleep -Seconds 1 }
    if (Test-Ollama) { Write-Host "Ollama 준비됨" } else { Write-Warning "Ollama 가 응답하지 않습니다. 무료 사건 생성은 실패할 수 있어요(유료는 상관없음)." }
} else {
    Write-Host "Ollama 이미 실행 중"
}

Set-Location $server
$ErrorActionPreference = "Continue"  # uvicorn 로그(stderr)를 오류로 보지 않게
Write-Host "API 서버: http://127.0.0.1:8000 (문서 /docs). 끄려면 Ctrl+C"
& $python -m uvicorn api.main:app --host 127.0.0.1 --port 8000