# Video (DDraw): draw filled point square (`FUN_006b7f20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b7f20` (80 bytes; cited in
`docs/research/re/replaced.tsv` and `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b7f20` | `ddraw_draw_point_rect` | 80 bytes (`0x006b7f20..0x006b7f6f`), `void __fastcall(int32_t *pt, uint8_t size, uint32_t color)`, `RET 4`. If `size != 0`, computes `r = size - 1`, builds `RECT(x-r, y-r, x+r+1, y+r+1)` via `USER32!SetRect`, and calls `FUN_006b77b0(left, top, right, bottom, color, 5)`. Verified by `tools/emu/ddraw_draw_point_rect.py --mutation-check` | not ported |

## `FUN_006b7f20` (`ddraw_draw_point_rect`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b7f20..0x006b7f29` | `test dl, dl; je done` | skip when size is 0 |
| `0x006b7f2a..0x006b7f4f` | `r = dl - 1`; `SetRect(&rc, x-r, y-r, x+r+1, y+r+1)` | build square bounding rect |
| `0x006b7f50..0x006b7f6f` | `call 0x6b77b0(left, top, right, bottom, color, 5); ret 4` | draw filled rect in DDraw driver |

## Verification

```sh
cd tools/emu
.venv/bin/python ddraw_draw_point_rect.py --exe /path/to/game.exe --mutation-check
```
