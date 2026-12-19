"""Regenerate the tray legend from the actual renderer, with equal example levels."""
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tray_art import level_color, render


def main():
    canvas = Image.new("RGB", (720, 218), "#171D26")
    draw = ImageDraw.Draw(canvas)
    bold = ImageFont.truetype("msyhbd.ttc", 20)
    label = ImageFont.truetype("msyh.ttc", 16)
    for i, title in enumerate(("未充电", "正在充电")):
        x = i * 360
        draw.text((x + 180, 31), title, font=bold, fill="#F5F8FB", anchor="mm")
        for j, (kind, caption) in enumerate((("mouse", "鼠标"), ("headset", "耳机"))):
            center = x + 106 + 148 * j
            rgba = render("89", 16, level_color(89), kind, bool(i))
            icon = Image.frombytes("RGBA", (16, 16), rgba)
            zoom = icon.resize((96, 96), Image.Resampling.NEAREST)
            canvas.paste(zoom, (center - 48, 60), zoom)
            canvas.paste(icon, (center - 29, 177), icon)
            draw.text((center + 12, 184), caption, font=label, fill="#D3DCE7", anchor="mm")
    draw.line((359, 23, 359, 195), fill="#37404F")
    canvas.save(ROOT / "docs" / "tray-icons.png")


if __name__ == "__main__":
    main()
