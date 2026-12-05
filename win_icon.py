# -*- coding: utf-8 -*-
"""Native tray icons. Mice use free-standing numerals, headsets a filled capsule.

The desktop build uses antialiased type. The standalone tray can also render
compact bitmap glyphs when Pillow is unavailable.
"""

from __future__ import annotations

import ctypes
import os
import struct
import tempfile
from ctypes import wintypes
from functools import lru_cache
from typing import Optional

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:
    Image = None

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
STYLE_BADGE = "badge"
STYLE_HEADSET = "headset"
STYLE_KEYBOARD = "keyboard"
STYLES = (STYLE_NUMBER, STYLE_BADGE, STYLE_HEADSET, STYLE_KEYBOARD)

PLATE_COLOR = (28, 30, 34, 235)
RIM_COLOR = (150, 156, 166, 255)
CREST_COLOR = (232, 235, 240, 255)
OUTLINE_COLOR = (16, 17, 19, 190)
CAPSULE_INK = (16, 29, 33, 255)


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


@lru_cache(maxsize=1)
def _tray_font():
    try:
        return ImageFont.truetype("segoeuib.ttf", 128)
    except OSError:
        return ImageFont.load_default(size=128)


def _numeric_icon(text, size, color, headset):
    side = size * 4
    canvas = Image.new("RGBA", (side, side))
    if headset:
        inset = round(side / 8)
        ImageDraw.Draw(canvas).rounded_rectangle(
            (0, inset, side - 1, side - 1 - inset), radius=side // 4, fill=color)

    font = _tray_font()
    # Bearings and advance widths include blank space, especially around "1".
    # Fit the painted pixels and use the same cap height for every reading.
    text = "–" if text in ("-", "--") else text
    mask = font.getmask(text, mode="L")
    bounds = mask.getbbox()
    if bounds:
        ink = Image.frombytes("L", mask.size, bytes(mask)).crop(bounds)
        _, top, _, bottom = font.getbbox("0")
        # Quantize the top and bottom margins together on the final pixel grid.
        cap_height = 4 * (size - 2 * round(size * (0.24 if headset else 0.14)))
        scale = cap_height / (bottom - top) if text == "–" else cap_height / ink.height
        max_width = 4 * (size - 2 * max(1, round(size * 0.065)))
        width = max(1, min(max_width, round(ink.width * scale)))
        height = max(1, round(ink.height * scale))
        ink = ink.resize((width, height), Image.Resampling.LANCZOS)
        mask = Image.new("L", canvas.size)
        mask.paste(ink, ((side - width) // 2, (side - height) // 2))
        if not headset:
            radius = max(1, round(side * 0.047))
            outline = mask.filter(ImageFilter.MaxFilter(2 * radius + 1))
            canvas.paste(OUTLINE_COLOR, mask=outline)
        canvas.paste(CAPSULE_INK if headset else (*color, 255), mask=mask)
    return canvas.resize((size, size), Image.Resampling.BOX).tobytes()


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
                plate_color=PLATE_COLOR) -> bytes:
    """把文字渲染成 size×size 的 RGBA 像素（返回 size*size*4 字节，行优先）。"""
    if style is True:
        style = STYLE_BADGE
    elif style is False:
        style = STYLE_NUMBER
    if style not in STYLES:
        style = STYLE_NUMBER

    text = text.replace("—", "-")
    if Image is not None and style in (STYLE_NUMBER, STYLE_HEADSET):
        return _numeric_icon(text, size, color, style == STYLE_HEADSET)
    n = len(text)
    gap = 1

    px = bytearray(size * size * 4)

    if style in (STYLE_BADGE, STYLE_HEADSET, STYLE_KEYBOARD):
        if style == STYLE_HEADSET:
            top = max(1, size // 8)
            _fill_round_rect(px, size, 0, top, size - 1, size - 1 - top,
                             size // 4, (*color, 255))
            color = CAPSULE_INK[:3]
        else:
            _draw_badge(px, size, plate_color)
            top = _draw_keyboard_crest(px, size) if style == STYLE_KEYBOARD else 1
        # 数字在整枚徽章内居中；顶部设备轮廓只占住自己的位置，不再把数字
        # 整体压到下半区。带轮廓的样式限制字号，保证数字不会顶到轮廓。
        area_x0, area_x1 = 1, size - 2
        area_w = area_x1 - area_x0 + 1
        area_h = size - 2
        scale = _fit_scale(text, area_w, area_h)
        if style in (STYLE_HEADSET, STYLE_KEYBOARD):
            scale = min(scale, max(1, size // 10))
    else:
        area_x0 = 0
        area_w = size
        area_h = size
        top = 0
        scale = _fit_scale(text, area_w, area_h)

    gw, gh = GLYPH_W * scale, GLYPH_H * scale
    total_w = n * gw + (n - 1) * gap
    total_h = gh
    ox = area_x0 + (area_w - total_w) // 2
    if style in (STYLE_BADGE, STYLE_HEADSET, STYLE_KEYBOARD):
        oy = 1 + (area_h - total_h) // 2
        if oy < top:
            oy = top
        if oy + total_h > size - 1:
            oy = size - 1 - total_h
    else:
        oy = (area_h - total_h) // 2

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
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010

user32.LoadImageW.restype = ctypes.c_void_p
user32.LoadImageW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.UINT,
                              ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.DestroyIcon.restype = wintypes.BOOL
user32.DestroyIcon.argtypes = [ctypes.c_void_p]
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
SM_CXSMICON = 49
if hasattr(user32, "GetDpiForWindow"):
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    user32.GetDpiForWindow.restype = wintypes.UINT

SIZES = (16, 20, 24, 32)
_icon_cache: dict[tuple, int] = {}
_tmp_dir: Optional[str] = None


def _ensure_tmp() -> str:
    global _tmp_dir
    if _tmp_dir is None:
        _tmp_dir = tempfile.mkdtemp(prefix="pulse-icons-")
    return _tmp_dir


def _tray_icon_size() -> int:
    if hasattr(user32, "GetDpiForWindow"):
        dpi = user32.GetDpiForWindow(user32.FindWindowW("Shell_TrayWnd", None))
        if dpi:
            return user32.GetSystemMetricsForDpi(SM_CXSMICON, dpi) or 16
    return user32.GetSystemMetrics(SM_CXSMICON) or 16


def make_hicon(text: str, color: tuple[int, int, int],
               style: str = STYLE_NUMBER) -> int:
    """按文字+颜色+形式生成（带缓存的）HICON；失败返回 0。"""
    if style is True:
        style = STYLE_BADGE
    elif style is False:
        style = STYLE_NUMBER
    if style not in STYLES:
        style = STYLE_NUMBER
    size = _tray_icon_size()
    key = (text, color, style, size)
    if key in _icon_cache:
        return _icon_cache[key]
    ico = build_ico([(size, render_rgba(text, size, color, style))])
    path = os.path.join(_ensure_tmp(), f"ico_{text}_{color[0]:02x}{color[1]:02x}"
                                       f"{color[2]:02x}_{style}_{size}.ico")
    try:
        with open(path, "wb") as f:
            f.write(ico)
    except OSError:
        return 0
    h = user32.LoadImageW(None, path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
    hicon = int(h) if h else 0
    _icon_cache[key] = hicon
    return hicon


def destroy_all() -> None:
    for h in _icon_cache.values():
        if h:
            try:
                user32.DestroyIcon(ctypes.c_void_p(h))
            except Exception:
                pass
    _icon_cache.clear()


def cleanup_files() -> None:
    """清掉临时目录里的 ico 文件。"""
    global _tmp_dir
    if _tmp_dir and os.path.isdir(_tmp_dir):
        for name in os.listdir(_tmp_dir):
            try:
                os.remove(os.path.join(_tmp_dir, name))
            except OSError:
                pass


if __name__ == "__main__":
    # 生成几个样例，方便肉眼检查
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_icon_preview")
    os.makedirs(out, exist_ok=True)
    for text, color, style, name in (
        ("82", (93, 220, 138), STYLE_NUMBER, "mouse82"),
        ("70", (93, 220, 138), STYLE_HEADSET, "headset70"),
        ("9", (255, 107, 107), STYLE_NUMBER, "mouse9"),
        ("100", (245, 196, 81), STYLE_HEADSET, "headset100"),
        ("25", (245, 196, 81), STYLE_NUMBER, "mouse25"),
        ("88", (93, 220, 138), STYLE_KEYBOARD, "keyboard88"),
        ("--", (150, 155, 160), STYLE_NUMBER, "empty"),
    ):
        imgs = [(s, render_rgba(text, s, color, style)) for s in SIZES]
        p = os.path.join(out, name + ".ico")
        with open(p, "wb") as f:
            f.write(build_ico(imgs))
        print("生成", p)
