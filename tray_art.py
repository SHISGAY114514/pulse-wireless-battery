"""Paint independent device and value strips. Frozen builds bake the common
sizes so the tray does not have to load a font or the panel's imaging stack.
"""
from functools import lru_cache
from pathlib import Path
import zlib

SIZES = (16, 20, 24, 32)
DEVICES = ("mouse", "headset")
MOUSE = (122, 225, 255, 255)
HEADSET = (211, 180, 255, 255)
BOLT = (255, 218, 64, 255)
OUTLINE = (12, 21, 30, 230)
GREEN, AMBER, RED = (93, 220, 138), (245, 196, 81), (255, 107, 107)
UNKNOWN, STALE = (150, 155, 160), (140, 145, 150)


def level_color(level):
    if level is None:
        return UNKNOWN
    return GREEN if level >= 60 else AMBER if level >= 30 else RED


HEADERS = [(kind, charging) for kind in DEVICES for charging in (False, True)]
VALUES = ([(str(i), level_color(i)) for i in range(101)]
          + [(str(i), STALE) for i in range(101)]
          + [("H", GREEN), ("M", AMBER), ("L", RED), ("V", UNKNOWN), ("--", UNKNOWN)])


@lru_cache(maxsize=1)
def _font():
    from PIL import ImageFont
    try:
        return ImageFont.truetype("segoeuib.ttf", 128)
    except OSError:
        return ImageFont.load_default(size=128)


def _finish(art, width, height):
    from PIL import Image, ImageFilter
    mask = art.getchannel("A")
    radius = max(1, round(art.width * .052))
    shadow = Image.new("RGBA", art.size)
    shadow.paste(OUTLINE, mask=mask.filter(ImageFilter.MaxFilter(radius * 2 + 1)))
    shadow.alpha_composite(art)
    return shadow.resize((width, height), Image.Resampling.BOX).tobytes()


def header_height(size):
    return round(size * 7.5 / 16)


def _header(size, kind, charging):
    from PIL import Image, ImageDraw
    height = header_height(size)
    art = Image.new("RGBA", (size * 6, height * 6))
    draw = ImageDraw.Draw(art)
    scale = art.width / 16

    def rect(x0, y0, x1, y1):
        return (round(x0*scale), round(y0*scale), round(x1*scale)-1, round(y1*scale)-1)

    def block(x0, y0, x1, y1, radius, color):
        draw.rounded_rectangle(rect(x0, y0, x1, y1), radius=round(radius*scale), fill=color)

    if kind == "mouse":
        # Sculpted shell, split buttons and a dark, elongated scroll wheel.
        x = 5 if charging else 8
        block(x-3, 0, x+3, 7.15, 2.6, MOUSE)
        block(x-.43, 0, x+.43, 3.55, .1, OUTLINE)
        block(x-.85, .85, x+.85, 3, .7, OUTLINE)
        block(x-2.95, 3.15, x+2.95, 3.95, .1, OUTLINE)
    else:
        x = 5 if charging else 8
        span = 4.8 if charging else 6
        draw.arc(rect(x-span, 0, x+span, 10), 180, 360, HEADSET, round(1.55*scale))
        for left in (x-span, x+span-3):
            block(left, 3.45, left+3, 7.1, .85, HEADSET)
    if charging:
        draw.polygon([(round(px*scale), round(py*scale)) for px, py in
                      ((13.3, 0), (15.8, 0), (14.1, 2.7), (16, 2.7),
                       (11.5, 7.3), (12.4, 4.15), (10.5, 4.15))], fill=BOLT)
    return _finish(art, size, height)


def _value(size, text, color, *, bare=False):
    from PIL import Image
    height = size if bare else size - header_height(size)
    art = Image.new("RGBA", (size * 4, height * 4), (*color, 0))
    font = _font()
    # At 100% DPI, half a pixel of kerning can close the counters in "88".
    # Place each digit on the native pixel grid with one clear column between.
    if size == 16 and not bare and text.isdecimal() and len(text) <= 3:
        widths = [(4 if digit == "1" else 6) - (len(text) == 3) for digit in text]
        x = (size - sum(widths) - len(widths) + 1) // 2
        for digit, width in zip(text, widths):
            mask = font.getmask(digit, mode="L")
            ink = Image.frombytes("L", mask.size, bytes(mask)).crop(mask.getbbox())
            ink = ink.resize((width * 4, art.height), Image.Resampling.LANCZOS)
            art.paste((*color, 255), (x * 4, 0), mask=ink)
            x += width + 1
        return _finish(art, size, height)
    dash = text in ("-", "--", "—")
    mask = font.getmask("–" if dash else text, mode="L")
    bounds = mask.getbbox()
    if bounds:
        ink = Image.frombytes("L", mask.size, bytes(mask)).crop(bounds)
        _, top, _, bottom = font.getbbox("0")
        cap = 4 * (size - 2 * round(size * .14)) if bare else art.height
        ratio = cap / ((bottom - top) if dash else ink.height)
        w = min(art.width - 2 * max(2, round(size * .16)), max(1, round(ink.width * ratio)))
        h = max(1, round(ink.height * ratio))
        ink = ink.resize((w, h), Image.Resampling.LANCZOS)
        art.paste((*color, 255), ((art.width-w)//2, (art.height-h)//2), mask=ink)
    return _finish(art, size, height)


def bake(directory):
    paths = []
    for size in SIZES:
        data = b"".join(_header(size, *args) for args in HEADERS)
        data += b"".join(_value(size, *args) for args in VALUES)
        path = Path(directory) / f"tray-{size}.rgba.z"
        path.write_bytes(zlib.compress(data))
        paths.append(str(path))
    return paths


@lru_cache(maxsize=1)
def _atlas(size):
    try:
        data = zlib.decompress(Path(__file__).with_name(f"tray-{size}.rgba.z").read_bytes())
    except (OSError, zlib.error):
        return None
    top = header_height(size)
    if len(data) == 4 * size * (top * len(HEADERS) + (size-top) * len(VALUES)):
        return data


def render(text, size, color, kind, charging=False):
    if kind not in DEVICES:
        return _value(size, text, color, bare=True)
    data = _atlas(size) if size in SIZES else None
    if data and (text, color) in VALUES:
        top = 4 * size * header_height(size)
        bottom = 4 * size * size - top
        a = HEADERS.index((kind, charging)) * top
        b = len(HEADERS) * top + VALUES.index((text, color)) * bottom
        return data[a:a+top] + data[b:b+bottom]
    return _header(size, kind, charging) + _value(size, text, color)
