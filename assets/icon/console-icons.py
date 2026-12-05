#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Renders the console packages' art from d2d.icns's 1024 px tile (d2d.svg rendered) and hero.png, on the
# tile's own #1e1b1b:
# - vita/: the PS Vita VPK's sce_sys files: icon0.png (128), the LiveArea's bg.png (840 x 500) and
#   startup.png (280 x 158), all 8-bit palette PNGs as the Vita's installer wants them;
# - switch.jpg (256): the Switch NRO's icon (nx_create_nro ICON takes a JPEG).
# Needs Pillow:  python3 assets/icon/console-icons.py
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
ICON = ROOT / "assets/icon"
BACKGROUND = (0x1E, 0x1B, 0x1B)

icns = Image.open(ICON / "d2d.icns")
icns.size = (1024, 1024)
icns.load()
tile = icns.crop(icns.getchannel("A").getbbox())   # the rounded tile, macOS inset dropped
hero = Image.open(ICON / "hero.png").convert("RGBA")


def canvas(width, height):
    return Image.new("RGBA", (width, height), BACKGROUND + (255,))


def place(out, art, width, centre_y):
    height = round(art.height * width / art.width)
    out.alpha_composite(art.resize((width, height), Image.LANCZOS), ((out.width - width) // 2, centre_y - height // 2))


def palette(image):
    return image.convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)


vita = ICON / "vita"
vita.mkdir(exist_ok=True)
icon = canvas(128, 128)
place(icon, tile, 128, 64)
palette(icon).save(vita / "icon0.png", optimize=True)
bg = canvas(840, 500)
place(bg, tile, 300, 200)
place(bg, hero, 760, 420)
palette(bg).save(vita / "bg.png", optimize=True)
startup = canvas(280, 158)
place(startup, tile, 100, 62)
place(startup, hero, 260, 135)
palette(startup).save(vita / "startup.png", optimize=True)

switch = canvas(256, 256)
place(switch, tile, 256, 128)
switch.convert("RGB").save(ICON / "switch.jpg", quality=92)
