# UI: Waypoint UI sprite teardown (`FUN_0049c650`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0049c650` (76 bytes, `UI/UI/?`; cited in
`docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0049c650` | `waypoint_ui_free_sprites` | 76 bytes (`0x0049c650..0x0049c69b`), `void(void)`, plain `RET`, one callee (`FUN_00478a00`). Checks the three waypoint UI sprite pointers at `DAT_007bf071`, `DAT_007bf075`, and `DAT_007bf079` in sequence; for each nonzero pointer calls `FUN_00478a00(ECX=ptr)` and clears the global to zero. Called by `waypoint_ui_end` (`FUN_0049c700`). Verified by `tools/emu/waypoint_ui_free_sprites.py --mutation-check` | not ported |

## `FUN_0049c650` (`waypoint_ui_free_sprites`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0049c650..0x0049c668` | if `DAT_007bf071 != 0`: `CALL 0x478a00(ECX=ptr)`; `DAT_007bf071 = 0` | free first waypoint sprite |
| `0x0049c669..0x0049c681` | if `DAT_007bf075 != 0`: `CALL 0x478a00(ECX=ptr)`; `DAT_007bf075 = 0` | free second waypoint sprite |
| `0x0049c682..0x0049c69b` | if `DAT_007bf079 != 0`: `CALL 0x478a00(ECX=ptr)`; `DAT_007bf079 = 0`; `RET` | free third waypoint sprite |

## Verification

```sh
cd tools/emu
.venv/bin/python waypoint_ui_free_sprites.py --exe /path/to/game.exe --mutation-check
```
