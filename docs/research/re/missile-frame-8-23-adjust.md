# MISSILES: Missile frame 8 / 0x23 speed and acceleration adjust (`FUN_004d6590`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004d6590` (78 bytes; cited in
`docs/research/re/missiles.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004d6590` | `missile_frame_8_23_adjust` | 78 bytes (`0x004d6590..0x004d65dd`), fastcall (`ECX = missile`). Queries frame via `FUN_0064a3b0(missile)`. At frame `8`, calls `motion_set_accel(missile, 0, 0, 0x100, 0)` (`FUN_004da250`) and `FUN_00621780(missile, s16([missile+0x4c]) >> 1)` (arithmetic shift). At frame `0x23`, calls `FUN_00621780(missile, s16([missile+0x4c]) * 2)`. Tail-jumps to `FUN_004d30c0(missile)` on exit. Verified by `tools/emu/missile_frame_8_23_adjust.py --mutation-check` | not ported |

## `FUN_004d6590` (`missile_frame_8_23_adjust`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004d6590..0x004d65a2` | `eax = FUN_0064a3b0(esi)`; branch on `8` or `0x23` | check missile animation frame |
| `0x004d65a3..0x004d65b7` | frame `0x23`: `FUN_00621780(esi, s16([esi+0x4c]) * 2)`; `jmp FUN_004d30c0` | double frame rate/index |
| `0x004d65b8..0x004d65dd` | frame `8`: `motion_set_accel(esi, 0, 0, 0x100, 0)`; `FUN_00621780(esi, sar 1)`; `jmp FUN_004d30c0` | apply gravity and halve frame |

## Verification

```sh
cd tools/emu
.venv/bin/python missile_frame_8_23_adjust.py --exe /path/to/game.exe --mutation-check
```
