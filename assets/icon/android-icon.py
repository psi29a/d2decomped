#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Renders Android's adaptive launcher icon (API 26+) into assets/icon/android (an Android res tree)
# from d2d.icns's 1024 px tile (d2d.svg rendered): the art as the foreground
# layer, its pentagram circle 66 of the 108 dp (the safe zone) canvas so every launcher mask
# (circle, squircle, rounded square) shows all of it, on the tile's own
# #1e1b1b; and a monochrome layer (the art's bright lines) for Android 13's
# themed icons. Needs Pillow:  python3 assets/icon/android-icon.py
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "assets/icon/android"
DENSITIES = {"mdpi": 108, "hdpi": 162, "xhdpi": 216, "xxhdpi": 324, "xxxhdpi": 432}
CIRCLE = 0.825   # the pentagram circle's share of the 1024-unit tile (d2d.svg)
CIRCLE_DP = 66

icns = Image.open(ROOT / "assets/icon/d2d.icns")
icns.size = (1024, 1024)
icns.load()
tile = icns.crop(icns.getchannel("A").getbbox())   # the rounded tile, macOS inset dropped


def foreground(px):
    size = round(px * CIRCLE_DP / CIRCLE / 108)
    out = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    out.alpha_composite(tile.resize((size, size), Image.LANCZOS), ((px - size) // 2, (px - size) // 2))
    return out


def monochrome(image):
    # Brightness above the dark background becomes coverage; the colour is the theme's.
    r, g, b, a = image.split()
    bright = Image.merge("RGB", (r, g, b)).convert("HSV").getchannel("V").point(lambda v: max(0, min(255, (v - 0x30) * 22 // 10)))
    alpha = Image.composite(bright, Image.new("L", image.size, 0), a)
    white = Image.new("RGBA", image.size, (255, 255, 255, 0))
    white.putalpha(alpha)
    return white


for name, px in DENSITIES.items():
    folder = RES / f"mipmap-{name}"
    folder.mkdir(parents=True, exist_ok=True)
    layer = foreground(px)
    layer.save(folder / "ic_launcher_foreground.png", optimize=True)
    monochrome(layer).save(folder / "ic_launcher_monochrome.png", optimize=True)
