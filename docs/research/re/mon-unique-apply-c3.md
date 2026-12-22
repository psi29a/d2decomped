# UNIT: Monster unique callback (id 0xc3) (`FUN_004ad890`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004ad890` (73 bytes, `UNIT/UNIT/?`;
cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ad890` | `mon_unique_apply_c3` | 73 bytes (`0x004ad890..0x004ad8d8`), `__fastcall void(void *unit, int unused, uint32_t flag)`, `RET 4`, three callees (`FUN_00621810`, `unit_stat_value`, `FUN_004ad6e0`). Returns early when `flag == 0`. Otherwise calls `FUN_00621810(unit, &flag, &local)`; if `unit != NULL`, `[unit+0x10] == 3`, and the updated `flag == 2`, reads `val = unit_stat_value(unit, 0xc, 0)` and calls `FUN_004ad6e0(EAX=(int32_t)val >> 1, unit, 0xc3)`. Verified by `tools/emu/mon_unique_apply_c3.py --mutation-check` | not ported |

## `FUN_004ad890` (`mon_unique_apply_c3`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004ad890..0x004ad8aa` | return if `flag == 0`; call `FUN_00621810(unit, &flag, &local)` | guard and query unit state |
| `0x004ad8ab..0x004ad8ba` | require `unit != 0`, `[unit+0x10] == 3`, updated `flag == 2` | filter mode 3 and result 2 |
| `0x004ad8bb..0x004ad8d8` | `v = unit_stat_value(unit, 0xc, 0)`, `FUN_004ad6e0(EAX=v>>1 (arith), unit, 0xc3)`; `RET 4` | apply halved level stat with id 0xc3 |

## Verification

```sh
cd tools/emu
.venv/bin/python mon_unique_apply_c3.py --exe /path/to/game.exe --mutation-check
```
