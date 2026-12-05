# icon

d2d's icon and the launcher's banner, and where each file is used.

## Change it

1. Edit `d2d.svg` (or `hero.svg` for the banner).
2. Re-render the files in the table below from it (rsvg-convert,
   ImageMagick, macOS iconutil). The exact commands weren't recorded:
   match each file's size and format as listed.
3. Re-run `cmake -S . -B build`: `d2d.bmp` is baked into d2d at configure.

## Licence

`d2d.svg` is the master. Goat skull & pentagram: **Designed by dgim-studio /
Freepik**, used under the Freepik license (see `LEGAL.md`), not the GPL. The
binary half is ours.

## The files

The rest are rendered from it (rsvg-convert, ImageMagick, macOS iconutil):

| file | used by |
|---|---|
| `d2d.icns` | D2D.app (macOS bundle icon), inset to the 824/1024 macOS grid |
| `d2d.ico` + `d2d.rc` | d2d-launcher.exe, d2d.exe (Windows) |
| `d2d.png` (256) | the launcher's window icon (Qt resource) |
| `d2d.bmp` (64, BMP4 with alpha) | d2d's window/dock icon (SDL_LoadBMP, embedded at configure) |
| `android/` (res tree: `mipmap-*`, `values`) from `d2d.icns` (`android-icon.py`) | the Android APK's adaptive launcher icon: foreground, monochrome (themed icons), background `#1e1b1b` |
| `hero.png` (1120 wide) from `hero.svg` | the launcher's banner, 2x its 560 px width |
| `vita/` (`icon0.png` 128, LiveArea `bg.png` 840 x 500 and `startup.png` 280 x 158, 8-bit palette; `template.xml`) from `d2d.icns` and `hero.png` (`console-icons.py`) | the PS Vita VPK's `sce_sys` |
| `switch.jpg` (256) from `d2d.icns` (`console-icons.py`) | the Switch NRO's icon |
| `steam-*.png` from `steam-*.svg` (`steam-render.sh`) | Steam library art for the Deck's Non-Steam Game: capsule 600x900, wide 920x430, hero 1920x620, logo (the wordmark, transparent) |

`hero.svg` draws `d2d.svg` beside the wordmark: AvQest (freeware, GemFonts / Imitation Warehouse; the Exocet look-alike famfonts offers for Diablo),
converted to outlines, so no font is needed to render it.
