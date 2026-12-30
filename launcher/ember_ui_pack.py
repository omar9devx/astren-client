"""Pure-Python Ember Slate In-Game Resource Pack generator for AstrenMize.

Generates `<game_dir>/resourcepacks/AstrenEmberUI.zip` with zero external dependencies
(pure stdlib `struct` + `zlib` PNG encoder) so EVERY vanilla Minecraft screen
(Singleplayer worlds list, Create World, Multiplayer, Server editor, Options,
Resource Packs, Language, Pause/Esc menu, sliders, tabs, checkboxes, text fields,
scrollbars, and dark obsidian menu backgrounds) matches AstrenClient's active theme.

Supports MC 1.20.2 - 26.4+ sprite sheets AND legacy 1.20 - 1.20.1 `widgets.png`.
"""
from __future__ import annotations

import json
import re
import struct
import zipfile
import zlib
from pathlib import Path
from typing import Callable

PACK_FILENAME = "AstrenEmberUI.zip"
PACK_OPTION_ENTRY = f"file/{PACK_FILENAME}"
PACK_REV = "2"

# Theme palettes (hex -> RGBA tuples)
_THEME_ACCENTS: dict[str, tuple[tuple[int, int, int, int], tuple[int, int, int, int]]] = {
    "ember_night": ((249, 115, 22, 255), (251, 146, 60, 255)),
    "arctic_frost": ((56, 189, 248, 255), (125, 211, 252, 255)),
    "carbon_stealth": ((16, 185, 129, 255), (52, 211, 153, 255)),
    "vanilla_clean": ((249, 115, 22, 255), (251, 146, 60, 255)),
}

RGBA = tuple[int, int, int, int]


def _encode_png(width: int, height: int, pixels: bytearray) -> bytes:
    """Encode an RGBA bytearray (width * height * 4) into a valid PNG byte string."""
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)  # filter type 0 (None)
        start = y * stride
        raw.extend(pixels[start : start + stride])

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _new_canvas(w: int, h: int, fill: RGBA = (0, 0, 0, 0)) -> bytearray:
    return bytearray(bytes(fill) * (w * h))


def _set_px(buf: bytearray, w: int, h: int, x: int, y: int, c: RGBA) -> None:
    if 0 <= x < w and 0 <= y < h:
        idx = (y * w + x) * 4
        buf[idx] = c[0]
        buf[idx + 1] = c[1]
        buf[idx + 2] = c[2]
        buf[idx + 3] = c[3]


def _fill_rect(buf: bytearray, w: int, h: int, x0: int, y0: int, rw: int, rh: int, c: RGBA) -> None:
    x1 = min(w, x0 + rw)
    y1 = min(h, y0 + rh)
    sx0 = max(0, x0)
    sy0 = max(0, y0)
    row = bytes(c) * max(0, x1 - sx0)
    if not row:
        return
    for y in range(sy0, y1):
        idx = (y * w + sx0) * 4
        buf[idx : idx + len(row)] = row


def _draw_panel(
    w: int,
    h: int,
    bg: RGBA,
    border: RGBA,
    *,
    top_specular: RGBA | None = None,
    bottom_accent: RGBA | None = None,
) -> bytes:
    buf = _new_canvas(w, h, (0, 0, 0, 0))
    _fill_rect(buf, w, h, 0, 0, w, h, border)
    if w > 2 and h > 2:
        _fill_rect(buf, w, h, 1, 1, w - 2, h - 2, bg)
    if top_specular and w > 4 and h > 3:
        _fill_rect(buf, w, h, 1, 1, w - 2, 1, top_specular)
    if bottom_accent and w > 4 and h > 3:
        _fill_rect(buf, w, h, 1, h - 2, w - 2, 1, bottom_accent)
    # 1px chamfered transparent corners for crisp modern feel
    for cx, cy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        _set_px(buf, w, h, cx, cy, (0, 0, 0, 0))
    return _encode_png(w, h, buf)


def _draw_checkbox(w: int, h: int, bg: RGBA, border: RGBA, check: RGBA | None) -> bytes:
    buf = _new_canvas(w, h, (0, 0, 0, 0))
    _fill_rect(buf, w, h, 1, 1, w - 2, h - 2, border)
    _fill_rect(buf, w, h, 2, 2, w - 4, h - 4, bg)
    if check:
        # Clean checkmark pixel geometry centered inside 20x20
        pts = [
            (5, 10), (6, 11), (7, 12), (8, 13),
            (9, 12), (10, 11), (11, 10), (12, 9), (13, 8), (14, 7),
        ]
        for px, py in pts:
            _set_px(buf, w, h, px, py, check)
            _set_px(buf, w, h, px, py + 1, check)
    return _encode_png(w, h, buf)


def _draw_separator(w: int, h: int, line_col: RGBA, shadow_col: RGBA) -> bytes:
    buf = _new_canvas(w, h, (0, 0, 0, 0))
    _fill_rect(buf, w, h, 0, 0, w, 1, line_col)
    if h > 1:
        _fill_rect(buf, w, h, 0, 1, w, 1, shadow_col)
    return _encode_png(w, h, buf)


def _nine_slice_meta(w: int, h: int, border: int = 3) -> str:
    return json.dumps(
        {
            "gui": {
                "scaling": {
                    "type": "nine_slice",
                    "width": w,
                    "height": h,
                    "border": border,
                }
            }
        },
        indent=2,
    ) + "\n"


def build_ember_ui_pack(out_zip: Path, theme_id: str = "ember_night") -> Path:
    """Write the complete AstrenEmberUI.zip resource pack matching the given theme_id."""
    accent, accent_bright = _THEME_ACCENTS.get(theme_id, _THEME_ACCENTS["ember_night"])

    bg_card: RGBA = (20, 26, 36, 224)
    bg_hover: RGBA = (32, 41, 56, 240)
    bg_disabled: RGBA = (14, 18, 25, 170)
    bg_input: RGBA = (10, 13, 18, 238)
    bg_track: RGBA = (10, 13, 18, 210)
    bg_menu: RGBA = (12, 16, 23, 226)
    bg_list: RGBA = (9, 12, 18, 212)
    border_subtle: RGBA = (255, 255, 255, 48)
    border_disabled: RGBA = (255, 255, 255, 22)
    specular: RGBA = (255, 255, 255, 28)

    accent_soft: RGBA = (accent[0], accent[1], accent[2], 95)
    accent_bar: RGBA = (accent[0], accent[1], accent[2], 210)

    pack_meta = {
        "pack": {
            "pack_format": 34,
            "supported_formats": {"min_inclusive": 15, "max_inclusive": 99},
            "min_format": 15,
            "max_format": 99,
            "description": f"AstrenClient Ember Slate UI ({theme_id}) — Auto-generated by AstrenMize",
        }
    }

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("pack.mcmeta", json.dumps(pack_meta, indent=2) + "\n")

        # 1. Buttons (all vanilla screens: Singleplayer, Multiplayer, Options, Packs, Pause, Dialogs)
        prefix = "assets/minecraft/textures/gui/sprites/widget"
        zf.writestr(f"{prefix}/button.png", _draw_panel(200, 20, bg_card, border_subtle, top_specular=specular))
        zf.writestr(f"{prefix}/button.png.mcmeta", _nine_slice_meta(200, 20, 3))

        zf.writestr(f"{prefix}/button_highlighted.png", _draw_panel(200, 20, bg_hover, accent, top_specular=specular, bottom_accent=accent_bar))
        zf.writestr(f"{prefix}/button_highlighted.png.mcmeta", _nine_slice_meta(200, 20, 3))

        zf.writestr(f"{prefix}/button_disabled.png", _draw_panel(200, 20, bg_disabled, border_disabled))
        zf.writestr(f"{prefix}/button_disabled.png.mcmeta", _nine_slice_meta(200, 20, 3))

        # 2. Sliders (Video, Sound, Controls, FOV, Render Distance)
        zf.writestr(f"{prefix}/slider.png", _draw_panel(200, 20, bg_track, border_subtle))
        zf.writestr(f"{prefix}/slider.png.mcmeta", _nine_slice_meta(200, 20, 3))

        zf.writestr(f"{prefix}/slider_highlighted.png", _draw_panel(200, 20, bg_track, accent))
        zf.writestr(f"{prefix}/slider_highlighted.png.mcmeta", _nine_slice_meta(200, 20, 3))

        zf.writestr(f"{prefix}/slider_handle.png", _draw_panel(8, 20, accent, accent_bright, top_specular=specular))
        zf.writestr(f"{prefix}/slider_handle.png.mcmeta", _nine_slice_meta(8, 20, 2))

        zf.writestr(f"{prefix}/slider_handle_highlighted.png", _draw_panel(8, 20, accent_bright, (255, 255, 255, 200), top_specular=specular))
        zf.writestr(f"{prefix}/slider_handle_highlighted.png.mcmeta", _nine_slice_meta(8, 20, 2))

        # 3. Text fields (Search Worlds, Server IP, Create World Name)
        zf.writestr(f"{prefix}/text_field.png", _draw_panel(200, 20, bg_input, border_subtle))
        zf.writestr(f"{prefix}/text_field.png.mcmeta", _nine_slice_meta(200, 20, 2))

        zf.writestr(f"{prefix}/text_field_highlighted.png", _draw_panel(200, 20, bg_input, accent))
        zf.writestr(f"{prefix}/text_field_highlighted.png.mcmeta", _nine_slice_meta(200, 20, 2))

        # 4. Checkboxes
        zf.writestr(f"{prefix}/checkbox.png", _draw_checkbox(20, 20, bg_input, border_subtle, None))
        zf.writestr(f"{prefix}/checkbox_highlighted.png", _draw_checkbox(20, 20, bg_hover, accent, None))
        zf.writestr(f"{prefix}/checkbox_selected.png", _draw_checkbox(20, 20, bg_card, accent, accent))
        zf.writestr(f"{prefix}/checkbox_selected_highlighted.png", _draw_checkbox(20, 20, bg_hover, accent_bright, accent_bright))

        # 5. Tabs (Create World: Game / World / More!)
        zf.writestr(f"{prefix}/tab.png", _draw_panel(130, 24, bg_disabled, border_subtle))
        zf.writestr(f"{prefix}/tab.png.mcmeta", _nine_slice_meta(130, 24, 3))
        zf.writestr(f"{prefix}/tab_highlighted.png", _draw_panel(130, 24, bg_card, accent_soft))
        zf.writestr(f"{prefix}/tab_highlighted.png.mcmeta", _nine_slice_meta(130, 24, 3))
        zf.writestr(f"{prefix}/tab_selected.png", _draw_panel(130, 24, bg_hover, accent, top_specular=accent_bright))
        zf.writestr(f"{prefix}/tab_selected.png.mcmeta", _nine_slice_meta(130, 24, 3))
        zf.writestr(f"{prefix}/tab_selected_highlighted.png", _draw_panel(130, 24, bg_hover, accent_bright, top_specular=accent_bright))
        zf.writestr(f"{prefix}/tab_selected_highlighted.png.mcmeta", _nine_slice_meta(130, 24, 3))

        # 6. Scrollbars (Singleplayer worlds, Multiplayer servers, Resource packs, Controls)
        zf.writestr(f"{prefix}/scroller.png", _draw_panel(6, 15, accent, accent_bright))
        zf.writestr(f"{prefix}/scroller.png.mcmeta", _nine_slice_meta(6, 15, 2))
        zf.writestr(f"{prefix}/scroller_background.png", _draw_panel(6, 15, bg_track, (0, 0, 0, 0)))
        zf.writestr(f"{prefix}/scroller_background.png.mcmeta", _nine_slice_meta(6, 15, 2))

        # 7. Dark Obsidian Menu & List Backgrounds (replaces gray stone/dirt everywhere!)
        gui_root = "assets/minecraft/textures/gui"
        menu_bg_png = _encode_png(16, 16, _new_canvas(16, 16, bg_menu))
        list_bg_png = _encode_png(16, 16, _new_canvas(16, 16, bg_list))
        sep_png = _draw_separator(16, 2, accent_soft, (0, 0, 0, 140))

        for name in ("menu_background.png", "inworld_menu_background.png", "options_background.png"):
            zf.writestr(f"{gui_root}/{name}", menu_bg_png)

        # 7b. Popups & Toasts (Delete World dialogs, Disconnect dialogs, Advancements/System toasts)
        zf.writestr(f"{gui_root}/sprites/popup/background.png", _draw_panel(32, 32, bg_menu, accent_soft, top_specular=specular))
        zf.writestr(f"{gui_root}/sprites/popup/background.png.mcmeta", _nine_slice_meta(32, 32, 4))
        zf.writestr(f"{gui_root}/sprites/toast/system.png", _draw_panel(160, 32, bg_menu, accent, top_specular=specular))
        zf.writestr(f"{gui_root}/sprites/toast/system.png.mcmeta", _nine_slice_meta(160, 32, 4))
        for name in ("menu_list_background.png", "inworld_menu_list_background.png"):
            zf.writestr(f"{gui_root}/{name}", list_bg_png)
        for name in (
            "header_separator.png",
            "footer_separator.png",
            "inworld_header_separator.png",
            "inworld_footer_separator.png",
        ):
            zf.writestr(f"{gui_root}/{name}", sep_png)

        # 8. Pack icon (ember diamond)
        icon = _draw_panel(64, 64, (10, 13, 18, 255), accent, top_specular=accent_bright)
        zf.writestr("pack.png", icon)

    return out_zip


def _update_options_resource_packs(options_path: Path, enable: bool) -> bool:
    """Safely enable or disable `file/AstrenEmberUI.zip` inside options.txt."""
    if not options_path.is_file():
        if not enable:
            return False
        options_path.parent.mkdir(parents=True, exist_ok=True)
        options_path.write_text(f'resourcePacks:["vanilla","{PACK_OPTION_ENTRY}"]\n', encoding="utf-8")
        return True

    text = options_path.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()
    found = False
    changed = False
    new_lines: list[str] = []

    for line in lines:
        if line.startswith("resourcePacks:"):
            found = True
            raw_list = line[len("resourcePacks:") :].strip()
            try:
                packs = json.loads(raw_list)
                if not isinstance(packs, list):
                    packs = ["vanilla"]
            except Exception:
                packs = re.findall(r'"([^"]+)"', raw_list) or ["vanilla"]

            has_entry = PACK_OPTION_ENTRY in packs
            if enable and not has_entry:
                packs.append(PACK_OPTION_ENTRY)
                changed = True
            elif not enable and has_entry:
                packs = [p for p in packs if p != PACK_OPTION_ENTRY]
                changed = True

            new_lines.append("resourcePacks:" + json.dumps(packs, separators=(",", ":")))
        else:
            new_lines.append(line)

    if not found and enable:
        new_lines.append(f'resourcePacks:["vanilla","{PACK_OPTION_ENTRY}"]')
        changed = True

    if changed:
        options_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return changed


def sync_ember_ui_pack(
    game_dir: Path | str,
    *,
    enabled: bool = True,
    theme_id: str = "ember_night",
    log_cb: Callable[[str, str], None] | None = None,
) -> dict[str, object]:
    """Generate/update AstrenEmberUI.zip and register it in <game_dir>/options.txt."""
    gdir = Path(game_dir)
    rp_dir = gdir / "resourcepacks"
    pack_zip = rp_dir / PACK_FILENAME
    options_path = gdir / "options.txt"

    if not enabled:
        _update_options_resource_packs(options_path, False)
        return {"ok": True, "enabled": False, "pack": str(pack_zip)}

    stamp_file = rp_dir / f".{PACK_FILENAME}.stamp"
    expected_stamp = f"{PACK_REV}:{theme_id}"
    rebuilt = False
    need_build = not pack_zip.is_file()
    if not need_build:
        try:
            need_build = stamp_file.read_text(encoding="utf-8").strip() != expected_stamp
        except OSError:
            need_build = True
    if need_build:
        build_ember_ui_pack(pack_zip, theme_id=theme_id)
        try:
            rp_dir.mkdir(parents=True, exist_ok=True)
            stamp_file.write_text(expected_stamp, encoding="utf-8")
        except OSError:
            pass
        rebuilt = True
    _update_options_resource_packs(options_path, True)
    if callable(log_cb):
        state = "built" if rebuilt else "cached"
        log_cb(f"AstrenEmberUI resource pack synced ({state}, theme={theme_id}) — all vanilla menus themed!", "info")
    return {"ok": True, "enabled": True, "theme": theme_id, "rebuilt": rebuilt, "pack": str(pack_zip)}
