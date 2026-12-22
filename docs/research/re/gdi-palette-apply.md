# GDI: Apply 256-entry palette (`FUN_006c7fa0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006c7fa0` (84 bytes; cited in
`docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c7fa0` | `gdi_palette_apply` | 84 bytes (`0x006c7fa0..0x006c7ff3`), fastcall `ECX` 256-entry RGBQUAD array: copies 256 entries into `DAT_00989c40` with bytes 0 and 2 swapped (R/B swap, byte 3 untouched), calls `GDI32!SetPaletteEntries(DAT_0098a160, 0, 0x100, src)`, and copies all 256 dwords to `DAT_007c8cc8`. Verified by `tools/emu/gdi_palette_apply.py --mutation-check` | not ported |

## `FUN_006c7fa0` (`gdi_palette_apply`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c7fa0..0x006c7fd0` | 256-entry loop writing `[B, G, R]` into `0x989c40..0x98a040` | R/B channel swap copy |
| `0x006c7fd1..0x006c7fe4` | `GDI32!SetPaletteEntries([0x98a160], 0, 0x100, esi)` | update GDI HPALETTE |
| `0x006c7fe5..0x006c7ff3` | `rep movsd` 0x100 dwords to `0x7c8cc8`; `ret` | save raw palette copy |

## Verification

```sh
cd tools/emu
.venv/bin/python gdi_palette_apply.py --exe /path/to/game.exe --mutation-check
```
