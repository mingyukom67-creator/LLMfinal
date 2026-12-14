# PC 를 다시 켠 뒤 한 번에 복구: API 서버(+Ollama) → 임시 터널(새 주소) → 그 주소로 웹 빌드 → Cloudflare Pages 배포.
#   powershell -ExecutionPolicy Bypass -File deploy\restart_all.ps1
# 필요: cloudflared 설치, wrangler 로그인(npx wrangler login 한 번), Node.js.
# 임시 터널(trycloudflare)은 켤 때마다 주소가 바뀌어서 매번 웹을 다시 빌드·배포합니다. 도메인을 연결한 이름 있는 터널로 바꾸면 이 과정이 필요 없어요.
$ErrorActionPreference = "Continue"
$root = Split-Path $PSScriptRoot -Parent          # the-clue
$server = Join-Path $root "server"
$project = "cluess"                                 # Cloudflare Pages 프로젝트 이름(주소 cluess-cch.pages.dev)
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")

function Test-Url($u) { try { Invoke-RestMethod $u -TimeoutSec 5 | Out-Null; $true } catch { $false } }

# 1) API 서버
if (-not (Test-Url "http://127.0.0.1:8000/health")) {
    Write-Host "API 서버를 켭니다..."
    Start-Process powershell -ArgumentList "-NoProfile","-ExecutionPolicy","Bypass","-File","`"$server\start_server.ps1`"" -WindowStyle Hidden
    for ($i = 0; $i -lt 40 -and -not (Test-Url "http://127.0.0.1:8000/health"); $i++) { Start-Sleep 1 }
}
if (-not (Test-Url "http://127.0.0.1:8000/health")) { Write-Error "API 서버가 켜지지 않았어요"; exit 1 }
Write-Host "API 서버 OK"

# 2) 임시 터널(429 한도면 기다렸다 다시)
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
$url = $null
for ($try = 1; $try -le 5 -and -not $url; $try++) {
    $err = Join-Path $env:TEMP "cf_quick.err"
    Remove-Item $err -ErrorAction SilentlyContinue
    $cf = Start-Process cloudflared -ArgumentList "tunnel","--no-autoupdate","--url","http://127.0.0.1:8000" -RedirectStandardError $err -RedirectStandardOutput (Join-Path $env:TEMP "cf_quick.out") -PassThru -WindowStyle Hidden
    for ($i = 0; $i -lt 25 -and -not $url -and -not $cf.HasExited; $i++) {
        Start-Sleep 2
        $m = Select-String -Path $err -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($m) { $url = $m.Matches[0].Value }
    }
    if (-not $url) { Write-Host "터널 실패($try): 60초 뒤 다시 시도"; Start-Sleep 60 }
}
if (-not $url) { Write-Error "임시 터널을 만들지 못했어요(Cloudflare 한도). 잠시 뒤 다시 실행하세요"; exit 1 }
for ($i = 0; $i -lt 15 -and -not (Test-Url "$url/health"); $i++) { Start-Sleep 2 }
Write-Host "터널: $url"

# 3) 웹 빌드(이 주소로) → 4) 배포
Set-Location $root
$env:CI = "1"
$env:EXPO_PUBLIC_API_URL = $url
if (Test-Path dist) { Remove-Item dist -Recurse -Force }
cmd /c "npx expo export -p web"
if ($LASTEXITCODE -ne 0) { Write-Error "웹 빌드 실패"; exit 1 }
cmd /c "npx wrangler pages deploy dist --project-name $project --commit-dirty=true"
if ($LASTEXITCODE -ne 0) { Write-Error "배포 실패(npx wrangler login 을 확인하세요)"; exit 1 }
Write-Host "완료: https://cluess-cch.pages.dev (API: $url)"