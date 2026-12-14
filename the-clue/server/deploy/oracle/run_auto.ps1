# 자동 생성(auto_launch.py) → 성공하면 push.ps1 로 설치·배포. Claude 세션과 상관없이 혼자 돌도록 별도 프로세스로 실행합니다.
#   Start-Process powershell -ArgumentList "-NoProfile","-ExecutionPolicy","Bypass","-File","run_auto.ps1" -WindowStyle Hidden
# 로그: %TEMP%\oci_auto_launch.log(생성 시도), %TEMP%\oci_push.log(설치·배포), %TEMP%\oci_run_auto.status(현재 단계)
$here = $PSScriptRoot
$py = Join-Path $here "..\..\..\..\the-clue-finetune\.venv\Scripts\python.exe"
$status = Join-Path $env:TEMP "oci_run_auto.status"
$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUNBUFFERED = "1"
Set-Location $here
"launching $(Get-Date -Format s)" | Set-Content $status
& $py -X utf8 auto_launch.py --interval 180 *>> (Join-Path $env:TEMP "oci_auto_launch.log")
$ip = (Select-String -Path (Join-Path $env:TEMP "oci_auto_launch.log") -Pattern '^PUBLIC_IP=(.+)$' | Select-Object -Last 1).Matches.Groups[1].Value
if (-not $ip) { "launch_failed $(Get-Date -Format s)" | Set-Content $status; exit 1 }
"pushing $ip $(Get-Date -Format s)" | Set-Content $status
Start-Sleep 90   # 서버 첫 부팅·SSH 준비
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $here "push.ps1") -Ip $ip *>> (Join-Path $env:TEMP "oci_push.log")
if ($LASTEXITCODE -eq 0) { "done $ip $(Get-Date -Format s)" | Set-Content $status } else { "push_failed $ip $(Get-Date -Format s)" | Set-Content $status }