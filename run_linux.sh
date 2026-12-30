#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# Silence Intel Haswell Vulkan / libva iHD & hybrid_drv_video warnings
export LIBVA_MESSAGING_LEVEL="${LIBVA_MESSAGING_LEVEL:-0}"
export MESA_LOG_LEVEL="${MESA_LOG_LEVEL:-error}"
export WEBKIT_DISABLE_DMABUF_RENDERER="${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
export mesa_glthread="${mesa_glthread:-true}"

if [ -z "${LIBVA_DRIVER_NAME:-}" ]; then
  # Fast sysfs-based check (avoids spawning lspci on every launch)
  has_ihd=0
  for drv in /usr/lib64/dri/iHD_drv_video.so /usr/lib/x86_64-linux-gnu/dri/iHD_drv_video.so /usr/lib/dri/iHD_drv_video.so; do
    if [ -f "$drv" ]; then has_ihd=1; break; fi
  done
  if [ "$has_ihd" -eq 0 ]; then
    for drv in /usr/lib64/dri/i965_drv_video.so /usr/lib/x86_64-linux-gnu/dri/i965_drv_video.so /usr/lib/dri/i965_drv_video.so; do
      if [ -f "$drv" ]; then
        export LIBVA_DRIVER_NAME="i965"
        break
      fi
    done
  fi
fi

if [ ! -d ".venv" ]; then
  echo "[Astren] Creating the Python environment..."
  python3 -m venv .venv --system-site-packages 2>/dev/null || python3 -m venv .venv
fi
if [ ! -x ".venv/bin/python" ]; then
  echo "[Astren] The .venv environment is incomplete. Rename or remove .venv, then run again." >&2
  exit 1
fi

# Fast dependency stamp check: avoids spawning a second Python interpreter on every warm boot
req_stamp=""
if [ -f "requirements.txt" ]; then
  req_stamp="$(stat -c '%s-%Y' requirements.txt 2>/dev/null || wc -c < requirements.txt)"
fi
stamp_file=".venv/.astren-deps-ready"
if [ ! -f "$stamp_file" ] || [ "$(cat "$stamp_file" 2>/dev/null || true)" != "$req_stamp" ]; then
  if ! .venv/bin/python -c 'import importlib.util,sys; sys.exit(any(importlib.util.find_spec(x) is None for x in ("requests","PIL","psutil","webview")))'; then
    echo "[Astren] Installing missing Python dependencies..."
    if ! .venv/bin/python -m pip install -r requirements.txt; then
      echo "[Astren] Dependency installation failed. Check the error above and retry this command." >&2
      exit 1
    fi
  fi
  printf '%s' "$req_stamp" > "$stamp_file"
fi
exec .venv/bin/python app.py "$@"
