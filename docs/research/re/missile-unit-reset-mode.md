# GAME: Missile unit mode reset (`FUN_0059f8a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0059f8a0` (62 bytes;
cited in `docs/research/re/list-head-drop-then-zero.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0059f8a0` | `missile_unit_reset_mode` | 62 bytes (`0x0059f8a0..0x0059f8dd`), `__fastcall void(void *game, void *unit, uint32_t mode)`, `RET 4`, three callees (`missile_data_alloc`, `list_head_drop_then_zero`, `FUN_00541650`). Returns early if `unit == NULL`. Otherwise calls `missile_data_alloc(unit)`, masks `[unit+0xc4] &= 0xfffffff5` (clearing bits 1 and 3), writes `mode` to `[unit+0xc]`, calls `list_head_drop_then_zero(game, unit)`, and calls `FUN_00541650(game, unit, 0, 0, 0)`. Verified by `tools/emu/missile_unit_reset_mode.py --mutation-check` | not ported |

## `FUN_0059f8a0` (`missile_unit_reset_mode`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0059f8a0..0x0059f8ac` | check `unit (EDX) != 0`; return early if null | null guard |
| `0x0059f8ad..0x0059f8c3` | `missile_data_alloc(unit)`, `[unit+0xc4] &= 0xfffffff5`, `[unit+0xc] = mode` | alloc missile data, clear flags, set mode |
| `0x0059f8c4..0x0059f8dd` | `list_head_drop_then_zero(game, unit)`, `FUN_00541650(game, unit, 0, 0, 0)`; `RET 4` | drop list head and finish update |

## Verification

```sh
cd tools/emu
.venv/bin/python missile_unit_reset_mode.py --exe /path/to/game.exe --mutation-check
```
