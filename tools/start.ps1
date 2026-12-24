# 한 번에 실행: 최신 코드 받기 → (필요할 때만) 플러그인 빌드·설치 → 게임 실행 → 채팅 창
# 사용법: tools\start.bat 더블클릭  (또는 PowerShell에서 tools\start.ps1)
#   -NoGame : 게임은 켜지 않음 (이미 켜져 있을 때)
#   -NoChat : 채팅 창은 켜지 않음
#   -Rebuild: 바뀐 게 없어도 플러그인을 다시 빌드
param([switch]$NoGame, [switch]$NoChat, [switch]$Rebuild)

$ErrorActionPreference = "Stop"
try {
$Repo = Split-Path -Parent $PSScriptRoot
# 창이 바로 꺼져도 무슨 일이 있었는지 볼 수 있게 기록을 남긴다
try { Start-Transcript -Path (Join-Path $PSScriptRoot "start.log") -Force | Out-Null } catch {}
$Game = if ($env:XSE_FO4_GAME_PATH) { $env:XSE_FO4_GAME_PATH } else { "C:\Program Files (x86)\Steam\steamapps\common\Fallout 4" }
$PluginDir = Join-Path $Repo "plugin"
$Dll = Join-Path $PluginDir "build\windows\x64\release\FalloutAICompanion.dll"
$Installed = Join-Path $Game "Data\F4SE\Plugins\FalloutAICompanion.dll"

function Step($n, $text) { Write-Host "`n[$n/5] $text" -ForegroundColor Cyan }

Set-Location $Repo

Step 1 "최신 코드 받기"
git pull
if ($LASTEXITCODE -ne 0) { throw "git pull 실패. 직접 고친 파일이 있으면 알려 주세요." }
git submodule update --init --recursive | Out-Null
Write-Host ("코드 버전: " + (git log -1 --format="%h %cd" --date=format:"%m-%d %H:%M"))

Step 2 "플러그인 빌드 (바뀐 게 있을 때만)"
$needBuild = $Rebuild -or -not (Test-Path $Dll)
if (-not $needBuild) {
    $dllTime = (Get-Item $Dll).LastWriteTime
    $changed = Get-ChildItem (Join-Path $PluginDir "src"), (Join-Path $PluginDir "xmake.lua") -Recurse -File |
        Where-Object { $_.LastWriteTime -gt $dllTime }
    $needBuild = [bool]$changed
}
if ($needBuild) {
    Push-Location $PluginDir
    xmake build -y
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { throw "빌드 실패. 위의 빨간 error 부분을 복사해서 보내 주세요." }
} else {
    Write-Host "플러그인은 바뀐 게 없어서 건너뜀"
}

Step 3 "플러그인 설치"
if (Get-Process -Name "Fallout4" -ErrorAction SilentlyContinue) {
    if ($needBuild) { Write-Host "게임이 켜져 있어서 새 플러그인을 넣지 못했어요. 게임을 끄고 다시 실행하세요." -ForegroundColor Yellow }
    else { Write-Host "게임이 이미 켜져 있음 (플러그인 그대로)" }
} else {
    $same = (Test-Path $Installed) -and ((Get-FileHash $Dll).Hash -eq (Get-FileHash $Installed).Hash)
    if ($same) { Write-Host "이미 최신 플러그인이 설치돼 있음" }
    else {
        New-Item -ItemType Directory -Force -Path (Split-Path $Installed) | Out-Null
        Copy-Item $Dll $Installed -Force
        Write-Host "설치함: $Installed"
    }
}

Step 4 "게임 실행"
if ($NoGame) { Write-Host "건너뜀 (-NoGame)" }
elseif (Get-Process -Name "Fallout4" -ErrorAction SilentlyContinue) { Write-Host "이미 켜져 있음" }
else {
    Start-Process -FilePath (Join-Path $Game "f4se_loader.exe") -WorkingDirectory $Game
    Write-Host "f4se_loader.exe 로 실행함"
}

Step 5 "채팅 창"
if ($NoChat) { Write-Host "건너뜀 (-NoChat)"; exit 0 }
try {
    $tags = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://localhost:11434/api/tags").Content
    # 가드레일 판정 모델이 없으면 한 번만 받는다 (약 2GB)
    if ($tags -notmatch '"qwen2\.5:3b"') {
        Write-Host "가드레일 판정 모델(qwen2.5:3b)을 처음 한 번 내려받아요..."
        ollama pull qwen2.5:3b
    }
}
catch { Write-Host "Ollama가 꺼져 있는 것 같아요. 시작 메뉴에서 Ollama를 켜 주세요." -ForegroundColor Yellow }

# 더블클릭으로 실행하면 conda가 켜져 있지 않아서, 'python'이 윈도우 스토어 가짜 실행 파일(WindowsApps)로
# 잡힐 수 있다. 그건 실행해도 바로 꺼지므로 건너뛰고, 실제로 tkinter까지 불러와지는 python만 쓴다.
$candidates = @()
if ($env:CONDA_PREFIX) { $candidates += (Join-Path $env:CONDA_PREFIX "python.exe") }
$candidates += @(
    "$env:USERPROFILE\anaconda3\python.exe", "$env:USERPROFILE\miniconda3\python.exe",
    "$env:LOCALAPPDATA\anaconda3\python.exe", "$env:LOCALAPPDATA\miniconda3\python.exe",
    "$env:ProgramData\anaconda3\python.exe", "$env:ProgramData\miniconda3\python.exe"
)
$candidates += (Get-Command python -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
$candidates += (Get-Command py -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
$py = $null
foreach ($c in $candidates) {
    if (-not $c -or -not (Test-Path $c) -or $c -like "*WindowsApps*") { continue }
    $ErrorActionPreference = "Continue"   # 시험 실행의 오류 출력 때문에 스크립트가 멈추지 않게
    try { & $c -c "import tkinter" 2>&1 | Out-Null; $ok = ($LASTEXITCODE -eq 0) } catch { $ok = $false }
    $ErrorActionPreference = "Stop"
    if ($ok) { $py = $c; break }
}
if (-not $py) { throw "쓸 수 있는 python을 찾지 못했어요. Anaconda Prompt를 열고 tools\start.bat 을 실행해 보세요." }
Write-Host "python: $py"
& $py (Join-Path $Repo "companion\chat.py")
if ($LASTEXITCODE -ne 0) { throw "채팅 창이 오류로 꺼졌어요 (위의 오류 메시지를 보내 주세요)" }

} catch {
    Write-Host "`n오류: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "자세한 기록: $PSScriptRoot\start.log"
    exit 1
} finally {
    try { Stop-Transcript | Out-Null } catch {}
}
