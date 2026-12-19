# -*- coding: utf-8 -*-
"""DPI-aware tray icon resources with a small standalone bitmap fallback."""

from __future__ import annotations

import ctypes
import os
import struct
from collections import OrderedDict
from ctypes import wintypes
import tray_art

# ---- 3x5 点阵数字（每行 3 位，"1" 点亮）----
DIGITS = {
    "H": ("101", "101", "111", "101", "101"),
    "M": ("101", "111", "111", "101", "101"),
    "L": ("100", "100", "100", "100", "111"),
    "V": ("101", "101", "101", "101", "010"),
    "-": ("000", "000", "111", "000", "000"),
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "001", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
    "%": ("101", "001", "010", "100", "101"),
}

GLYPH_W, GLYPH_H = 3, 5

STYLE_NUMBER = "number"
STYLE_MOUSE = "mouse"
STYLE_BADGE = "badge"
STYLE_HEADSET = "headset"
STYLE_KEYBOARD = "keyboard"
STYLES = (STYLE_NUMBER, STYLE_MOUSE, STYLE_BADGE, STYLE_HEADSET, STYLE_KEYBOARD)

PLATE_COLOR = (28, 30, 34, 235)
RIM_COLOR = (150, 156, 166, 255)
CREST_COLOR = (232, 235, 240, 255)
OUTLINE_COLOR = (16, 17, 19, 190)


# ---------------- 基础像素操作 ----------------
def _put(px: bytearray, size: int, x: int, y: int, rgba) -> None:
    if 0 <= x < size and 0 <= y < size:
        i = (y * size + x) * 4
        px[i:i + 4] = bytes(rgba)


def _get(px: bytearray, size: int, x: int, y: int):
    i = (y * size + x) * 4
    return (px[i], px[i + 1], px[i + 2], px[i + 3])


def _fill_rect(px: bytearray, size: int, x0: int, y0: int, x1: int, y1: int,
               rgba) -> None:
    for y in range(max(0, y0), min(size - 1, y1) + 1):
        for x in range(max(0, x0), min(size - 1, x1) + 1):
            _put(px, size, x, y, rgba)


def _fill_round_rect(px: bytearray, size: int, x0: int, y0: int, x1: int,
                     y1: int, radius: int, rgba) -> None:
    """圆角矩形；角部按半径做 45° 内收，小尺寸下足够像圆角。"""
    radius = max(0, radius)
    for y in range(max(0, y0), min(size - 1, y1) + 1):
        for x in range(max(0, x0), min(size - 1, x1) + 1):
            cx = min(x - x0, x1 - x)
            cy = min(y - y0, y1 - y)
            if cx < radius and cy < radius and cx + cy < radius:
                continue
            _put(px, size, x, y, rgba)


def _add_rim(px: bytearray, size: int, rgba) -> None:
    """给已有不透明区域的最外圈补 1px 描边（先收集再画，避免越描越粗）。"""
    edge = []
    for y in range(size):
        for x in range(size):
            if _get(px, size, x, y)[3] == 0:
                continue
            border = x == 0 or y == 0 or x == size - 1 or y == size - 1
            if not border:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < size and 0 <= ny < size and \
                            _get(px, size, nx, ny)[3] == 0:
                        border = True
                        break
            if border:
                edge.append((x, y))
    for x, y in edge:
        _put(px, size, x, y, rgba)


# ---------------- 徽章与设备轮廓 ----------------
def _draw_badge(px: bytearray, size: int, plate_color) -> None:
    radius = max(2, size // 5)
    _fill_round_rect(px, size, 0, 0, size - 1, size - 1, radius, plate_color)
    _add_rim(px, size, RIM_COLOR)


def _draw_keyboard_crest(px: bytearray, size: int) -> int:
    """画键盘轮廓，返回数字区域的起始 y。"""
    c = CREST_COLOR
    if size >= 32:
        _fill_round_rect(px, size, 7, 1, size - 8, 7, 2, c)
        _fill_round_rect(px, size, 8, 2, size - 9, 6, 1, PLATE_COLOR)
        for x in (9, 12, 15, 18, 21):
            _fill_rect(px, size, x, 3, x + 1, 5, c)
        return 9
    if size >= 24:
        _fill_round_rect(px, size, 5, 1, size - 6, 5, 1, c)
        _fill_round_rect(px, size, 6, 2, size - 7, 4, 1, PLATE_COLOR)
        for x in (7, 10, 13, 16):
            _fill_rect(px, size, x, 2, x + 1, 3, c)
        return 7
    _fill_rect(px, size, 2, 1, size - 3, 3, c)
    _fill_rect(px, size, 3, 2, size - 4, 2, PLATE_COLOR)
    for x in (4, 7, 10):
        _fill_rect(px, size, x, 2, x + 1, 2, c)
    return 4


# ---------------- 渲染 ----------------
def _fit_scale(text: str, max_w: int, max_h: int) -> int:
    n = len(text)
    scale = 1
    while True:
        w = n * GLYPH_W * (scale + 1) + (n - 1)
        h = GLYPH_H * (scale + 1)
        if w > max_w or h > max_h:
            break
        scale += 1
    return scale


def render_rgba(text: str, size: int, color: tuple[int, int, int],
                style: str = STYLE_NUMBER,
                plate_color=PLATE_COLOR, *, charging=False) -> bytes:
    """把文字渲染成 size×size 的 RGBA 像素（返回 size*size*4 字节，行优先）。"""
    if style is True:
        style = STYLE_BADGE
    elif style is False:
        style = STYLE_NUMBER
    if style not in STYLES:
        style = STYLE_NUMBER

    text = text.replace("—", "-")
    # No devices yet: the temporary dash needs neither a font nor Pillow.
    if style in tray_art.DEVICES or (style == STYLE_NUMBER and text != "--"):
        try:
            return tray_art.render(text, size, color, style, charging)
        except ImportError:
            pass  # Optional Pillow dependency for standalone diagnostics.

    px = bytearray(size * size * 4)
    top, margin = 0, 0
    if style in (STYLE_BADGE, STYLE_KEYBOARD):
        _draw_badge(px, size, plate_color)
        margin = 1
        top = _draw_keyboard_crest(px, size) if style == STYLE_KEYBOARD else 1
    elif style in tray_art.DEVICES:
        top = tray_art.header_height(size)
        center = (size - (5 if charging else 0)) // 2
        if style == STYLE_MOUSE:
            _fill_round_rect(px, size, center-3, 0, center+3, top-2, 2, tray_art.MOUSE)
            _fill_rect(px, size, center, 0, center, top//2, OUTLINE_COLOR)
        else:
            _fill_round_rect(px, size, center-5, 0, center+5, top-2, 2, tray_art.HEADSET)
            _fill_round_rect(px, size, center-2, 2, center+2, top, 1, (0,0,0,0))
        if charging:
            for y, bits in enumerate(("0011", "0110", "1111", "0110", "0100", "1000")):
                for x, bit in enumerate(bits):
                    if bit == "1":
                        _put(px, size, size-4+x, y, tray_art.BOLT)

    gap = 1
    scale = _fit_scale(text, size - 2*margin, size - top - margin)
    gw, gh = GLYPH_W * scale, GLYPH_H * scale
    ox = (size - len(text) * gw - (len(text)-1) * gap) // 2
    oy = top + (size - top - margin - gh) // 2

    # 逐字画
    for k, ch in enumerate(text):
        glyph = DIGITS.get(ch)
        if not glyph:
            continue
        gx = ox + k * (gw + gap)
        for gy, row in enumerate(glyph):
            for gxx, bit in enumerate(row):
                if bit != "1":
                    continue
                for dy in range(scale):
                    for dx in range(scale):
                        _put(px, size, gx + gxx * scale + dx,
                             oy + gy * scale + dy, (*color, 255))

    # 裸数字描一圈深色轮廓，保证在浅色/深色任务栏上都看得清；
    # 徽章本身已有浅银描边，不再向外扩一圈深色。
    if style == STYLE_NUMBER:
        edge = []
        for y in range(size):
            for x in range(size):
                if _get(px, size, x, y)[3] == 0:
                    continue
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < size and 0 <= ny < size and \
                            _get(px, size, nx, ny)[3] == 0:
                        edge.append((nx, ny))
        for x, y in edge:
            if _get(px, size, x, y)[3] == 0:
                _put(px, size, x, y, OUTLINE_COLOR)
    return bytes(px)


def build_ico(pngs: list[tuple[int, bytes]]) -> bytes:
    """把多张 RGBA 位图打包成 ICO 文件内容。"""
    entries = []
    blobs = []
    offset = 6 + 16 * len(pngs)
    for size, rgba in pngs:
        # BITMAPINFOHEADER
        bih = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0,
                          size * size * 4, 0, 0, 0, 0)
        # XOR 位图：32bpp BGRA，自下而上
        xor = bytearray()
        for y in range(size - 1, -1, -1):
            row = rgba[y * size * 4:(y + 1) * size * 4]
            for x in range(size):
                r, g, b, a = row[x * 4:x * 4 + 4]
                # 预乘不必要，Windows 直接用 alpha
                xor += bytes((b, g, r, a))
        # AND 掩码：1bpp，每行按 4 字节对齐，全 0（靠 alpha 通道）
        row_bytes = ((size + 31) // 32) * 4
        mask = b"\x00" * (row_bytes * size)
        blob = bih + bytes(xor) + mask
        blobs.append(blob)
        entries.append(struct.pack("<BBBBHHII", size if size < 256 else 0,
                                   size if size < 256 else 0, 0, 0, 1, 32,
                                   len(blob), offset))
        offset += len(blob)
    return (struct.pack("<HHH", 0, 1, len(pngs)) + b"".join(entries)
            + b"".join(blobs))


# ---------------- HICON 缓存 ----------------
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateIconFromResourceEx.restype = wintypes.HICON
user32.CreateIconFromResourceEx.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL,
                                           wintypes.DWORD, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.DestroyIcon.restype = wintypes.BOOL
user32.DestroyIcon.argtypes = [ctypes.c_void_p]
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
SM_CXSMICON = 49
if hasattr(user32, "GetDpiForWindow"):
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    user32.GetDpiForWindow.restype = wintypes.UINT

SIZES = (16, 20, 24, 32)
_icon_cache = OrderedDict()
ICON_LIMIT = 64


def _tray_icon_size() -> int:
    if hasattr(user32, "GetDpiForWindow"):
        dpi = user32.GetDpiForWindow(user32.FindWindowW("Shell_TrayWnd", None))
        if dpi:
            return user32.GetSystemMetricsForDpi(SM_CXSMICON, dpi) or 16
    return user32.GetSystemMetrics(SM_CXSMICON) or 16


def make_hicon(text: str, color: tuple[int, int, int],
               style: str = STYLE_NUMBER, *, charging=False) -> int:
    """按文字+颜色+形式生成（带缓存的）HICON；失败返回 0。"""
    if style is True:
        style = STYLE_BADGE
    elif style is False:
        style = STYLE_NUMBER
    if style not in STYLES:
        style = STYLE_NUMBER
    size = _tray_icon_size()
    charging = bool(charging and style in tray_art.DEVICES)
    key = (text, color, style, size, charging)
    if key in _icon_cache:
        _icon_cache.move_to_end(key)
        return _icon_cache[key]
    # One ICO directory header (6) + one directory entry (16). Windows
    # accepts the DIB resource directly. No temporary file or filesystem I/O.
    resource = build_ico([(size, render_rgba(text, size, color, style, charging=charging))])[22:]
    icon = user32.CreateIconFromResourceEx(resource, len(resource), True,
                                           0x00030000, size, size, 0)
    if not icon:
        return 0
    _icon_cache[key] = icon
    if len(_icon_cache) > ICON_LIMIT:
        _, old = _icon_cache.popitem(last=False)
        user32.DestroyIcon(old)
    return icon


def destroy_all():
    for icon in _icon_cache.values():
        user32.DestroyIcon(icon)
    _icon_cache.clear()


if __name__ == "__main__":
    # 生成几个样例，方便肉眼检查
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_icon_preview")
    os.makedirs(out, exist_ok=True)
    for text, color, style, name in (
        ("82", (93, 220, 138), STYLE_MOUSE, "mouse82"),
        ("70", (93, 220, 138), STYLE_HEADSET, "headset70"),
        ("9", (255, 107, 107), STYLE_MOUSE, "mouse9"),
        ("100", (245, 196, 81), STYLE_HEADSET, "headset100"),
        ("25", (245, 196, 81), STYLE_MOUSE, "mouse25"),
        ("88", (93, 220, 138), STYLE_KEYBOARD, "keyboard88"),
        ("--", (150, 155, 160), STYLE_NUMBER, "empty"),
    ):
        imgs = [(s, render_rgba(text, s, color, style)) for s in SIZES]
        p = os.path.join(out, name + ".ico")
        with open(p, "wb") as f:
            f.write(build_ico(imgs))
        print("生成", p)
