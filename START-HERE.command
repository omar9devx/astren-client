#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export PYTHONUNBUFFERED=1
export OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES
export NSAppSleepDisabled=YES
export PYWEBVIEW_GUI=cocoa
export PYTHONOPTIMIZE=1

DIAG_DIR="${HOME}/Library/Application Support/AstrenClient/diagnostics"
mkdir -p "$DIAG_DIR"
exec > >(tee "$DIAG_DIR/startup.log") 2>&1

# Remove macOS Gatekeeper quarantine attribute on downloaded ZIP folders so astren-core runs cleanly
if command -v xattr >/dev/null 2>&1; then
  xattr -dr com.apple.quarantine "$SCRIPT_DIR" >/dev/null 2>&1 || true
fi

# Detect Python 3.10+ (Apple Silicon Homebrew -> Intel Homebrew -> python.org Framework -> PATH)
PYTHON_BIN=""
for candidate in \
  /opt/homebrew/bin/python3 \
  /usr/local/bin/python3 \
  /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
  "$(command -v python3 2>/dev/null || true)"; do
  if [ -n "$candidate" ] && [ -x "$candidate" ]; then
    if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
      PYTHON_BIN="$candidate"
      break
    fi
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  echo "[Astren Client] Python 3.10+ not found on this Mac."
  echo "Install via Homebrew (brew install python) or https://www.python.org/downloads/macos/"
  if command -v osascript >/dev/null 2>&1; then
    osascript -e 'display alert "Astren Client — Python 3.10+ Required" message "Install Python 3.10+ from python.org or run: brew install python" as critical' >/dev/null 2>&1 || true
  fi
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[Astren Client] First run on macOS: creating Python environment..."
  "$PYTHON_BIN" -m venv .venv
fi

# Fast dependency stamp check (skips pip & extra Python process on warm boots)
req_stamp=""
if [ -f "requirements.txt" ]; then
  req_stamp="$(stat -f '%z-%m' requirements.txt 2>/dev/null || wc -c < requirements.txt)"
fi
stamp_file=".venv/.astren-deps-ready"
if [ ! -f "$stamp_file" ] || [ "$(cat "$stamp_file" 2>/dev/null || true)" != "$req_stamp" ]; then
  if ! .venv/bin/python -c 'import importlib.util,sys; sys.exit(any(importlib.util.find_spec(x) is None for x in ("requests","PIL","psutil","webview","objc")))'; then
    echo "[Astren Client] Installing macOS launcher dependencies (including Cocoa WKWebView)..."
    .venv/bin/python -m pip install --upgrade pip --quiet
    .venv/bin/python -m pip install -r requirements.txt
  fi
  printf '%s' "$req_stamp" > "$stamp_file"
fi

exec .venv/bin/python app.py "$@"
