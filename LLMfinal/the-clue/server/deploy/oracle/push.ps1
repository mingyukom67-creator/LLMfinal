# 이 PC → Oracle 서버로 The Clue API 배포(처음 설치와 업데이트 모두). 끝나면 웹을 새 서버 주소로 빌드해 Cloudflare Pages 에 배포합니다.
#   powershell -ExecutionPolicy Bypass -File push.ps1 -Ip <서버 공인 IP>
# 전제: 서버에 SSH 공개키(theclue_oracle.pub) 등록, 오라클 콘솔에서 80/443 인그레스 허용, npx wrangler login 완료.
# 서버 설정 파일은 이 PC 의 the-clue\.env.local 에서 서버에 필요한 값만 골라 만듭니다(값은 화면에 출력하지 않음).
param(
    [Parameter(Mandatory = $true)][string]$Ip,
    [string]$User = "ubuntu",
    [string]$Key = "$HOME\.ssh\theclue_oracle",
    [string]$PagesProject = "cluess",
    [switch]$SkipWeb
)
$ErrorActionPreference = "Stop"
$server = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent    # the-clue\server
$root = Split-Path $server -Parent                                   # the-clue
$domain = ($Ip -replace '\.', '-') + ".sslip.io"
$ssh = @("-i", $Key, "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=15")
$tmp = Join-Path $env:TEMP ("theclue_push_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $tmp | Out-Null
$env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")

try {
    Write-Host "== 1/5 서버 코드 묶기"
    $tgz = Join-Path $tmp "server.tgz"
    tar -czf $tgz --exclude=.venv --exclude=runs --exclude=finetune --exclude=__pycache__ --exclude=.pytest_cache `
        --exclude=server/data/games.db --exclude=murder_mystery.json --exclude=start_server.ps1 -C $root server
    if ($LASTEXITCODE -ne 0) { throw "tar 실패" }

    Write-Host "== 2/5 서버 설정 파일 만들기(.env.local 에서 필요한 값만)"
    $want = "ADMIN_USERNAME","ADMIN_PASSWORD_HASH","AUTH_SECRET","KAKAO_REST_API_KEY","OPENAI_API_KEY","OPENROUTER_API_KEY",
            "CORS_ORIGINS","LLAMA_PROVIDER","LLAMA_MODEL","PAID_LLAMA_PROVIDER","PAID_MODEL","PAID_MODEL_DESIGN","PAID_MODEL_SOLVER","GEMINI_API_KEY"
    $vals = @{}
    foreach ($l in Get-Content (Join-Path $root ".env.local") -Encoding UTF8) {
        if ($l -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$' -and $want -contains $Matches[1] -and $Matches[2].Trim()) { $vals[$Matches[1]] = $Matches[2].Trim() }
    }
    foreach ($k in "ADMIN_USERNAME","ADMIN_PASSWORD_HASH","AUTH_SECRET","KAKAO_REST_API_KEY") { if (-not $vals[$k]) { throw ".env.local 에 $k 가 없어요" } }
    # GPU 없는 서버라 무료 사건은 OpenRouter 무료 Qwen(키가 있을 때). 이 PC 의 Ollama 설정은 서버에 가져가지 않음
    if ($vals["OPENROUTER_API_KEY"]) { $vals["LLAMA_PROVIDER"] = "openrouter"; $vals.Remove("LLAMA_MODEL") }
    else { Write-Warning "OPENROUTER_API_KEY 가 없어 무료 사건은 서버에서 실패합니다(유료 gpt-4.1 은 동작)."; $vals["LLAMA_PROVIDER"] = "openrouter" }
    $vals["CORS_ORIGINS"] = "https://cluess-cch.pages.dev,http://localhost:8081,http://localhost:19006"
    $envFile = Join-Path $tmp "server.env"
    ($vals.GetEnumerator() | Sort-Object Name | ForEach-Object { "$($_.Name)=$($_.Value)" }) -join "`n" | Set-Content $envFile -Encoding ascii -NoNewline

    Write-Host "== 3/5 올리기($User@$Ip)"
    ssh @ssh "$User@$Ip" "sudo mkdir -p /opt/theclue && sudo chown $User`:$User /opt/theclue"
    scp @ssh $tgz $envFile "$User@$Ip`:/tmp/"
    ssh @ssh "$User@$Ip" "rm -rf /opt/theclue/server && tar -xzf /tmp/server.tgz -C /opt/theclue && mv /tmp/server.env /opt/theclue/.env.local && chmod 600 /opt/theclue/.env.local && rm /tmp/server.tgz"

    Write-Host "== 4/5 서버 설정(setup.sh): 패키지·서비스·HTTPS"
    ssh @ssh "$User@$Ip" "sudo bash /opt/theclue/server/deploy/oracle/setup.sh $domain"
    $ok = $false
    for ($i = 0; $i -lt 30 -and -not $ok; $i++) { try { Invoke-RestMethod "https://$domain/health" -TimeoutSec 5 | Out-Null; $ok = $true } catch { Start-Sleep 5 } }
    if (-not $ok) { throw "https://$domain/health 에 닿지 않아요. 오라클 콘솔의 보안 목록(Security List)에서 80·443 인그레스를 열었는지 확인하세요" }
    Write-Host "서버 OK: https://$domain"

    if (-not $SkipWeb) {
        Write-Host "== 5/5 웹 빌드·배포(API: https://$domain)"
        Set-Location $root
        $env:CI = "1"; $env:EXPO_PUBLIC_API_URL = "https://$domain"
        if (Test-Path dist) { Remove-Item dist -Recurse -Force }
        cmd /c "npx expo export -p web"; if ($LASTEXITCODE -ne 0) { throw "웹 빌드 실패" }
        cmd /c "npx wrangler pages deploy dist --project-name $PagesProject --commit-dirty=true"; if ($LASTEXITCODE -ne 0) { throw "배포 실패" }
    }
    Write-Host "완료. 웹: https://cluess-cch.pages.dev  API: https://$domain"
}
finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue   # 서버 설정 파일(비밀 값) 지우기
}