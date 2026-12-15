# ============================================================
#  WAS Monitor - 부팅 시 자동 실행 등록 (작업 스케줄러)
#
#  - 로그인하지 않아도 PC 부팅 시 SYSTEM 계정으로 백그라운드 실행
#  - 백엔드(8088) / 프론트엔드(80) 각각 별도 작업으로 등록
#  - 실행 배치 파일 자체에 자동 재시작 루프가 있음
#  - 로그: E:\was_log\backend.log (콘솔 창은 표시되지 않음)
#
#  사용법 (관리자 PowerShell):
#    powershell -ExecutionPolicy Bypass -File install-autostart.ps1            # 등록 + 즉시 시작
#    powershell -ExecutionPolicy Bypass -File install-autostart.ps1 -Uninstall # 해제 + 중지
# ============================================================
param([switch]$Uninstall, [switch]$NoStart)

$ErrorActionPreference = 'Stop'
$Root  = Split-Path -Parent $MyInvocation.MyCommand.Path

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
  Write-Host '[WAS Monitor] 관리자 권한이 필요합니다. PowerShell 을 "관리자 권한으로 실행" 후 다시 실행하세요.' -ForegroundColor Red
  exit 1
}
$Tasks = @(
  @{ Name = 'WAS Monitor Backend';  Bat = 'run-local-backend.bat';  Port = 8088 },
  @{ Name = 'WAS Monitor Frontend'; Bat = 'run-local-frontend.bat'; Port = 80 }
)

function Stop-WasMonitor {
  foreach ($t in $Tasks) {
    Stop-ScheduledTask -TaskName $t.Name -ErrorAction SilentlyContinue
  }
  # 배치 루프(cmd)와 그 자식(python/node) 정리
  $procs = Get-CimInstance Win32_Process | Where-Object {
    $_.CommandLine -match 'run-local-(backend|frontend)\.bat' -or
    ($_.Name -eq 'python.exe' -and $_.CommandLine -match '\bapp\.py\b' -and $_.CommandLine -notmatch '-c ') -or
    ($_.Name -eq 'node.exe'   -and $_.CommandLine -match 'WAS_Monitor\\frontend')
  }
  foreach ($p in $procs) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
}

if ($Uninstall) {
  Stop-WasMonitor
  foreach ($t in $Tasks) { Unregister-ScheduledTask -TaskName $t.Name -Confirm:$false -ErrorAction SilentlyContinue }
  Write-Host '[WAS Monitor] 자동 실행 해제 완료'
  return
}

# SYSTEM 계정 PATH 에는 사용자 설치 Python 이 없으므로 현재 위치를 찾아 넣어준다
$py = (Get-Command python -ErrorAction Stop).Source
$pyDir = Split-Path -Parent $py
$nodeDir = Split-Path -Parent (Get-Command node -ErrorAction Stop).Source
$pathPrefix = "$pyDir;$pyDir\Scripts;$nodeDir"

$settings = New-ScheduledTaskSettingsSet `
  -ExecutionTimeLimit ([TimeSpan]::Zero) `
  -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
  -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
  -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$trigger = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = 'PT30S'   # 네트워크/드라이브 준비 대기

foreach ($t in $Tasks) {
  $bat = Join-Path $Root $t.Bat
  $action = New-ScheduledTaskAction -Execute 'cmd.exe' `
    -Argument "/c `"set `"PATH=$pathPrefix;%PATH%`" && call `"$bat`"`"" `
    -WorkingDirectory $Root
  Register-ScheduledTask -TaskName $t.Name -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal `
    -Description "WAS Monitor 자동 실행 ($($t.Bat), port $($t.Port))" -Force -ErrorAction Stop | Out-Null
  Write-Host "[WAS Monitor] 작업 등록: $($t.Name)"
}

if (-not $NoStart) {
  # 수동으로 띄운 창이 있으면 포트 충돌하므로 정리 후 작업으로 시작
  Stop-WasMonitor
  Start-Sleep -Seconds 2
  foreach ($t in $Tasks) { Start-ScheduledTask -TaskName $t.Name -ErrorAction Stop }
  Write-Host '[WAS Monitor] 작업 시작됨 (백그라운드). http://localhost'
}
