# GAME: Grid item drop sweep (`FUN_00552140`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00552140` (191 bytes;
cited in `docs/research/re/itemmode.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00552140` | `grid_drop_items` | 191 bytes (`0x00552140..0x005521fe`), `__fastcall int(void *game, void *room, const int rect[4])`, `RET 4`, two callees (`FUN_005502f0`, `item_drop_at`). Clamps `rect[2]` (width) and `rect[3]` (height) signed to at most `12`, then steps `x` from `rect[0]+1` while `< rect[0]+w` and `y` from `rect[1]+1` while `< rect[1]+h` by `2`. For each `(x, y)` calls `FUN_005502f0(EAX=rect, ESI=&pt, room, 1, 1)`; when it returns `1`, calls `item_drop_at(game, room, &pt, 0)` and stops once `32` (`0x20`) drops occur. Returns `1`. Verified by `tools/emu/grid_drop_items.py --mutation-check` | not ported |

## `FUN_00552140` (`grid_drop_items`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00552140..0x0055218a` | signed clamp `rect[2]` and `rect[3]` to `0xc`, compute `x_end = x + w`, `y_end = y + h` | compute clamped grid bounds |
| `0x00552190..0x005521f0` | nested step-2 loops over `(x, y)`: call `0x5502f0`, if `EAX == 1` call `item_drop_at(game, room, &pt, 0)` and stop at `0x20` drops | probe tiles and drop up to 32 items |
| `0x005521f1..0x005521fe` | `EAX = 1`, `RET 4` | return success |

## Verification

```sh
cd tools/emu
.venv/bin/python grid_drop_items.py --exe /path/to/game.exe --mutation-check
```
