"""Materialise the WebKit2GTK helper processes for a PyInstaller bundle.

``libwebkit2gtk-4.1`` has the helper directory compiled in (e.g.
``/usr/libexec/webkit2gtk-4.1`` on Fedora/RHEL/openSUSE,
``/usr/lib/webkit2gtk-4.1`` on Arch, or
``/usr/lib/x86_64-linux-gnu/webkit2gtk-4.1`` on Debian/Ubuntu).

The bundle copies its own helpers to ``/tmp/astren-webkit-4.1`` matching the
patched path inside the bundled library, and falls back to symlinking/copying
host system helpers if any helper binary is absent so ``WebKitNetworkProcess``
never aborts with ``No such file or directory``.
"""

from __future__ import annotations

import os
import shutil
import sys

# Prevent blank/white screens and EGL/DMABUF crashes on Wayland + NVIDIA/AMD/Intel
# before libwebkit2gtk-4.1 initializes its compositor.
if sys.platform.startswith("linux"):
    os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")

_DST = "/tmp/astren-webkit-4.1"
_HOST_HELPER_DIRS = (
    "/usr/libexec/webkit2gtk-4.1",
    "/usr/lib/webkit2gtk-4.1",
    "/usr/lib64/webkit2gtk-4.1",
    "/usr/lib/x86_64-linux-gnu/webkit2gtk-4.1",
    "/usr/lib/aarch64-linux-gnu/webkit2gtk-4.1",
)


def _sync(src: str, dst: str) -> None:
    try:
        os.makedirs(dst, exist_ok=True)
    except OSError:
        return
    for root, _dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target_root = dst if rel == "." else os.path.join(dst, rel)
        try:
            os.makedirs(target_root, exist_ok=True)
        except OSError:
            continue
        for name in files:
            s = os.path.join(root, name)
            d = os.path.join(target_root, name)
            try:
                if not os.path.isfile(d) or os.path.getsize(d) != os.path.getsize(s):
                    shutil.copy2(s, d)
                os.chmod(d, 0o755)
            except OSError:
                pass


if hasattr(sys, "_MEIPASS"):
    _src = os.path.join(sys._MEIPASS, "webkit2gtk-4.1")
    if os.path.isdir(_src):
        _sync(_src, _DST)
    # Fallback: if bundled helpers were absent on a distro (e.g. Fedora /usr/libexec),
    # populate /tmp/astren-webkit-4.1 from the host webkit2gtk-4.1 helper directory.
    if not os.path.isfile(os.path.join(_DST, "WebKitNetworkProcess")):
        for _hdir in _HOST_HELPER_DIRS:
            if os.path.isfile(os.path.join(_hdir, "WebKitNetworkProcess")):
                _sync(_hdir, _DST)
                break
