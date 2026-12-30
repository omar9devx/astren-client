@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul 2>&1
cd /d "%~dp0"

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"
set "PYTHONOPTIMIZE=1"

set "DIAG_DIR=%APPDATA%\AstrenClient\diagnostics"
if not exist "%DIAG_DIR%" mkdir "%DIAG_DIR%" >nul 2>&1
set "STARTUP_LOG=%DIAG_DIR%\startup.log"

REM 1. Detect Python 3.13 / 3.12 / 3.10+ (py launcher, python, or python3)
set "PY_CMD="
py -3.13 --version >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3.13"
    goto :found_py
)
py -3.12 --version >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3.12"
    goto :found_py
)
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "PY_CMD=py -3"
        goto :found_py
    )
)
where python >nul 2>&1
if not errorlevel 1 (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "PY_CMD=python"
        goto :found_py
    )
)
where python3 >nul 2>&1
if not errorlevel 1 (
    python3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "PY_CMD=python3"
        goto :found_py
    )
)

:found_py
if not defined PY_CMD (
    echo [Astren Client] Python 3.10+ was not found on this PC.
    echo Download Python from https://www.python.org/downloads/windows/ and check "Add Python to PATH".
    echo [Astren Client] Python 3.10+ missing > "%STARTUP_LOG%"
    pause
    exit /b 1
)

REM 2. Create local virtual environment on first run
if not exist ".venv\Scripts\python.exe" (
    echo [Astren Client] First run: creating Python environment...
    %PY_CMD% -m venv .venv >> "%STARTUP_LOG%" 2>&1
    if errorlevel 1 (
        echo [Astren Client] Failed to create .venv. Check "%STARTUP_LOG%" for details.
        pause
        exit /b 1
    )
)

REM 3. Fast dependency stamp check (skips pip and extra Python process on warm boots)
set "REQ_STAMP=0"
for %%F in ("requirements.txt") do set "REQ_STAMP=%%~zF-%%~tF"
set "STAMP_FILE=.venv\.astren-deps-ready"
set "CUR_STAMP="
if exist "%STAMP_FILE%" set /p CUR_STAMP=<"%STAMP_FILE%"

if not "!CUR_STAMP!"=="!REQ_STAMP!" (
    ".venv\Scripts\python.exe" -c "import importlib.util,sys; sys.exit(any(importlib.util.find_spec(x) is None for x in ('requests','PIL','psutil','webview')))" >nul 2>&1
    if errorlevel 1 (
        echo [Astren Client] Installing Windows launcher dependencies...
        ".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet >> "%STARTUP_LOG%" 2>&1
        ".venv\Scripts\python.exe" -m pip install -r requirements.txt >> "%STARTUP_LOG%" 2>&1
        if errorlevel 1 (
            echo [Astren Client] Dependency installation failed. See "%STARTUP_LOG%".
            pause
            exit /b 1
        )
    )
    >"%STAMP_FILE%" echo !REQ_STAMP!
)

REM 4. Launch cleanly without keeping a console window open (unless CLI flags passed)
if "%~1"=="" (
    if exist ".venv\Scripts\pythonw.exe" (
        start "" ".venv\Scripts\pythonw.exe" "%~dp0app.py"
        exit /b 0
    )
)

".venv\Scripts\python.exe" "%~dp0app.py" %*
exit /b %ERRORLEVEL%
