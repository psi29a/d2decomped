# GDI square dot around a point (`FUN_00512e80`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00512e80` (66 bytes; cited in `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00512e80` | `gdi_draw_point_square` | 66 bytes (`0x00512e80..0x00512ec1`), `__fastcall` (`ECX` = `POINT*`, `DL` = size byte, `[ESP+4]` = palette color byte), `RET 4`. Returns immediately if `DL == 0`; otherwise builds `[x-r, y-r, x+r+1, y+r+1]` (`r = (DL - 1) & 0xff`) via `SetRect` and fills it with `FUN_00512d90`. Verified by `tools/emu/gdi_draw_point_square.py --mutation-check` | not ported |

## `FUN_00512e80` (`gdi_draw_point_square`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00512e80..0x00512e8f` | `test dl, dl`; `je`; `add dl, 0xff`; `movzx eax, dl` | skip if size is 0; compute `r = (size - 1) & 0xff` |
| `0x00512e90..0x00512eaf` | load `(x, y)` from `[ecx]`, `[ecx+4]`; `call [SetRect]` | fill stack `RECT` with `(x-r, y-r, x+r+1, y+r+1)` |
| `0x00512eb0..0x00512ec1` | `mov dl, [ebp+8]`; `lea ecx, [ebp-0x10]`; `call 0x512d90`; `ret 4` | draw filled rectangle in palette color `dl` |

## Verification

```sh
cd tools/emu
.venv/bin/python gdi_draw_point_square.py --exe /path/to/game.exe --mutation-check
```
