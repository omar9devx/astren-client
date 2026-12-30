@echo off
setlocal EnableExtensions EnableDelayedExpansion

set "ROOT_DIR=%~dp0"
set "PATH=%USERPROFILE%\.cargo\bin;%PATH%"
set "OUT_BIN=%ROOT_DIR%bin\astren-core.exe"
set "STAMP_FILE=%ROOT_DIR%bin\.rust_build_stamp"

set "RUST_PROFILE=release-fast"
if /I "%CI%"=="true" set "RUST_PROFILE=release-max"
if "%ASTREN_RELEASE_LTO%"=="1" set "RUST_PROFILE=release-max"

set "SRC_HASH="
set "TMP_HASH=%TEMP%\astren_rust_hash_%RANDOM%_%RANDOM%.tmp"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$r = $env:ROOT_DIR; $files = @(); $cargo = Join-Path $r 'rust_core\Cargo.toml'; if (Test-Path -LiteralPath $cargo) { $files += Get-Item -LiteralPath $cargo }; $src = Join-Path $r 'rust_core\src'; if (Test-Path -LiteralPath $src) { $files += Get-ChildItem -LiteralPath $src -Filter '*.rs' | Sort-Object Name }; $joined = ($files | ForEach-Object { (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }) -join ''; $joined = $env:RUST_PROFILE + ':' + $joined; $bytes = [Text.Encoding]::UTF8.GetBytes($joined); [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($bytes)).Replace('-', '').ToLower()" > "%TMP_HASH%" 2>nul
if exist "%TMP_HASH%" (
    set /p SRC_HASH=<"%TMP_HASH%"
    del /q "%TMP_HASH%" >nul 2>&1
)

if defined SRC_HASH if exist "%OUT_BIN%" if exist "%STAMP_FILE%" if not "%ASTREN_CLEAN_BUILD%"=="1" (
    set "OLD_HASH="
    set /p OLD_HASH=<"%STAMP_FILE%"
    if /I "!OLD_HASH!"=="!SRC_HASH!" (
        echo [Astren Rust] Native astren-core.exe is up-to-date ^(cached, profile=%RUST_PROFILE%^).
        exit /b 0
    )
)

where cargo >nul 2>nul
if errorlevel 1 (
    echo [Astren Rust] Cargo not found - auto-installing minimal Rust toolchain...
    set "RUST_TARGET=x86_64-pc-windows-msvc"
    if /I "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "RUST_TARGET=aarch64-pc-windows-msvc"
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri ('https://static.rust-lang.org/rustup/dist/' + $env:RUST_TARGET + '/rustup-init.exe') -OutFile (Join-Path $env:TEMP 'rustup-init.exe')"
    if exist "%TEMP%\rustup-init.exe" (
        "%TEMP%\rustup-init.exe" -y --profile minimal --default-toolchain stable --no-modify-path
        del /q "%TEMP%\rustup-init.exe" >nul 2>&1
    )
    set "PATH=%USERPROFILE%\.cargo\bin;%PATH%"
)

where cargo >nul 2>nul
if errorlevel 1 (
    echo [Astren Rust] Cargo unavailable; launcher will use Python Turbo Engine.
    exit /b 0
)

set "CARGO_INCREMENTAL=1"
where sccache >nul 2>nul
if not errorlevel 1 set "RUSTC_WRAPPER=sccache"

echo [Astren Rust] Building native Rust core ^(astren-core.exe, profile=%RUST_PROFILE%^)...
pushd "%ROOT_DIR%rust_core"
cargo build --profile "%RUST_PROFILE%"
if errorlevel 1 (
    echo [Astren Rust] Cargo build failed. If your Rust toolchain is older than 1.85, run: rustup update stable
    popd
    exit /b 1
)
popd

if not exist "%ROOT_DIR%bin" mkdir "%ROOT_DIR%bin"
copy /Y "%ROOT_DIR%rust_core\target\%RUST_PROFILE%\astren-core.exe" "%OUT_BIN%" >nul
if errorlevel 1 (
    echo [Astren Rust] Failed to copy built astren-core.exe to "%OUT_BIN%".
    exit /b 1
)

if defined SRC_HASH >"%STAMP_FILE%" echo !SRC_HASH!
echo [Astren Rust] Native Rust core ready: %OUT_BIN%
exit /b 0
