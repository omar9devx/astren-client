param(
    [switch]$OneFile,
    [switch]$Nuitka,
    [switch]$SkipNsis
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# 1. Build native Rust core (astren-core.exe)
$RustBat = Join-Path $PSScriptRoot "build_rust_core.bat"
$ErrorActionPreference = "Continue"
& $RustBat
$RustExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($RustExit -ne 0) { exit $RustExit }

# 2. Locate or bootstrap Python 3.13 / 3.12 / 3.10+ virtual environment
$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    $BasePy = $null
    $BaseArgs = @()
    $ErrorActionPreference = "Continue"
    foreach ($cand in @(
        @{ cmd = "py"; args = @("-3.13") },
        @{ cmd = "py"; args = @("-3.12") },
        @{ cmd = "py"; args = @("-3") },
        @{ cmd = "python"; args = @() },
        @{ cmd = "python3"; args = @() }
    )) {
        if (Get-Command $cand.cmd -ErrorAction SilentlyContinue) {
            & $cand.cmd @($cand.args + @("-c", "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)")) 2>$null
            if ($LASTEXITCODE -eq 0) {
                $BasePy = $cand.cmd
                $BaseArgs = $cand.args
                break
            }
        }
    }
    $ErrorActionPreference = "Stop"
    if (-not $BasePy) {
        Write-Error "Python 3.10+ (recommended 3.13) was not found. Install from https://www.python.org/downloads/windows/"
        exit 1
    }
    Write-Host "[Astren Build] Creating .venv using $BasePy $($BaseArgs -join ' ')..." -ForegroundColor Cyan
    $ErrorActionPreference = "Continue"
    & $BasePy @($BaseArgs + @("-m", "venv", ".venv"))
    $VenvExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($VenvExit -ne 0) { exit $VenvExit }
}

$Python = $VenvPython

# 3. Ensure launcher dependencies (including niquests, orjson — zero minecraft-launcher-lib via AstrenLaunch) are installed
$ErrorActionPreference = "Continue"
$ProbePy = "import importlib.util, sys; mods=('PyInstaller','webview','niquests','orjson','requests','PIL','psutil'); sys.exit(0 if all(importlib.util.find_spec(m) for m in mods) else 1)"
& $Python -c $ProbePy 2>$null
$DepsOk = ($LASTEXITCODE -eq 0)
if (-not $DepsOk) {
    Write-Host "[Astren Build] Installing/upgrading requirements (niquests, orjson, AstrenLaunch native core) and PyInstaller..." -ForegroundColor Cyan
    & $Python -m pip install --upgrade pip --quiet
    & $Python -m pip install --upgrade -r (Join-Path $PSScriptRoot "requirements.txt") pyinstaller
    $PipExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($PipExit -ne 0) { exit $PipExit }
}
$ErrorActionPreference = "Stop"

# 4. Package executable: Nuitka native C build OR fast PyInstaller --onedir (default) / --onefile
if ($Nuitka) {
    Write-Host "[Astren Build] Building native C-compiled executable with Nuitka..." -ForegroundColor Cyan
    $ErrorActionPreference = "Continue"
    & $Python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('nuitka') else 1)" 2>$null
    if ($LASTEXITCODE -ne 0) {
        & $Python -m pip install --upgrade nuitka ordered-set zstandard
        if ($LASTEXITCODE -ne 0) { $ErrorActionPreference = "Stop"; exit $LASTEXITCODE }
    }
    $NuitkaArgs = @(
        "-m", "nuitka",
        "--standalone",
        "--windows-console-mode=disable",
        "--assume-yes-for-downloads",
        "--output-dir=dist\nuitka",
        "--output-filename=AstrenClient.exe",
        "--include-data-dir=ui=ui",
        "--include-data-dir=assets=assets",
        "--include-data-dir=bin=bin",
        "--nofollow-import-to=PySide6,PyQt5,PyQt6,tkinter",
        "app.py"
    )
    if (Test-Path -LiteralPath "assets\astren-client.ico") {
        $NuitkaArgs += "--windows-icon-from-ico=assets\astren-client.ico"
    }
    & $Python @NuitkaArgs
    $NuitkaExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($NuitkaExit -ne 0) { exit $NuitkaExit }
    $ExePath = Join-Path $PSScriptRoot "dist\nuitka\app.dist\AstrenClient.exe"
} else {
    # Default to fast --onedir (zero %TEMP% unpack delay & fewer Defender false positives).
    # Pass -OneFile or set ASTREN_WIN_ONEFILE=1 for a single-file portable EXE.
    $UseOneFile = $OneFile -or ($env:ASTREN_WIN_ONEFILE -eq "1")
    if ($UseOneFile) {
        $env:ASTREN_WIN_ONEDIR = "0"
    } else {
        $env:ASTREN_WIN_ONEDIR = "1"
    }

    $env:PYTHONOPTIMIZE = "2"
    $PyiArgs = @("-m", "PyInstaller", "--noconfirm")
    if ($env:ASTREN_CLEAN_BUILD -eq "1") { $PyiArgs += "--clean" }
    $PyiArgs += "AstrenClient.spec"
    $ErrorActionPreference = "Continue"
    & $Python @PyiArgs
    $PyiExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($PyiExit -ne 0) { exit $PyiExit }

    $ExePath = if ($env:ASTREN_WIN_ONEDIR -eq "1") {
        Join-Path $PSScriptRoot "dist\AstrenClient\AstrenClient.exe"
    } else {
        Join-Path $PSScriptRoot "dist\AstrenClient.exe"
    }
}

if (-not (Test-Path -LiteralPath $ExePath)) {
    Write-Error "Build finished but executable was not found at: $ExePath"
    exit 1
}

# 5. Optional Authenticode code signing (set ASTREN_SIGN_PFX + ASTREN_SIGN_PASS, or ASTREN_SIGN_THUMBPRINT)
if ($env:ASTREN_SIGN_PFX -and (Test-Path -LiteralPath $env:ASTREN_SIGN_PFX)) {
    Write-Host "Signing AstrenClient.exe with PFX certificate..." -ForegroundColor Green
    signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /f $env:ASTREN_SIGN_PFX /p $env:ASTREN_SIGN_PASS $ExePath
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} elseif ($env:ASTREN_SIGN_THUMBPRINT) {
    Write-Host "Signing AstrenClient.exe with certificate store thumbprint..." -ForegroundColor Green
    signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /sha1 $env:ASTREN_SIGN_THUMBPRINT $ExePath
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$Hash = (Get-FileHash -LiteralPath $ExePath -Algorithm SHA256).Hash.ToLower()
"$Hash  AstrenClient.exe" | Out-File -FilePath (Join-Path $PSScriptRoot "dist\SHA256SUMS.txt") -Encoding ascii
Write-Host "Built Astren Client executable: $ExePath" -ForegroundColor Cyan
Write-Host "SHA-256: $Hash" -ForegroundColor Yellow

# 6. Build NSIS Setup installer automatically when makensis is available in onedir mode
if ((-not $Nuitka) -and (-not $SkipNsis) -and ($env:ASTREN_WIN_ONEDIR -eq "1")) {
    $NsisScript = Join-Path $PSScriptRoot "installer\AstrenClientSetup.nsi"
    $Makensis = Get-Command "makensis" -ErrorAction SilentlyContinue
    if ($Makensis -and (Test-Path -LiteralPath $NsisScript)) {
        Write-Host "[Astren Build] Building Windows Setup installer with NSIS..." -ForegroundColor Cyan
        $ErrorActionPreference = "Continue"
        & $Makensis.Source $NsisScript
        if ($LASTEXITCODE -eq 0) {
            Write-Host "Built NSIS Setup installer in dist\" -ForegroundColor Green
        }
        $ErrorActionPreference = "Stop"
    }
}
