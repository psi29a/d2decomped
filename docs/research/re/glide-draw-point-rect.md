# Video (Glide): draw filled point square (`FUN_0050c630`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050c630` (80 bytes; cited in
`docs/research/re/replaced.tsv` and `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050c630` | `glide_draw_point_rect` | 80 bytes (`0x0050c630..0x0050c67f`), `void __fastcall(int32_t *pt, uint8_t size, uint32_t color)`, `RET 4`. If `size != 0`, computes `r = size - 1`, builds `RECT(x-r, y-r, x+r+1, y+r+1)` via `USER32!SetRect`, and calls `FUN_0050bf50(left, top, right, bottom, color, 5)`. Verified by `tools/emu/glide_draw_point_rect.py --mutation-check` | not ported |

## `FUN_0050c630` (`glide_draw_point_rect`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050c630..0x0050c639` | `test dl, dl; je done` | skip when size is 0 |
| `0x0050c63a..0x0050c65f` | `r = dl - 1`; `SetRect(&rc, x-r, y-r, x+r+1, y+r+1)` | build square bounding rect |
| `0x0050c660..0x0050c67f` | `call 0x50bf50(left, top, right, bottom, color, 5); ret 4` | draw filled rect in Glide driver |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_draw_point_rect.py --exe /path/to/game.exe --mutation-check
```
