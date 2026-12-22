# UNIT: Monster unique callback (id 0xe1) (`FUN_004ad920`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004ad920` (73 bytes, `UNIT/UNIT/?`;
cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ad920` | `mon_unique_apply_e1` | 73 bytes (`0x004ad920..0x004ad968`), `__fastcall void(void *unit, int unused_edx, int unused_arg)`, `RET 4`, three callees (`FUN_00621810`, `unit_stat_value`, `FUN_004ad6e0`). Calls `FUN_00621810(unit, &out1, &out2)`; when `unit == NULL` or `[unit+0x10]` is `0` or `3`, and `out1 == 2`, reads `val = unit_stat_value(unit, 0xc, 0)` and calls `FUN_004ad6e0(EAX=val, unit, 0xe1)`. Verified by `tools/emu/mon_unique_apply_e1.py --mutation-check` | not ported |

## `FUN_004ad920` (`mon_unique_apply_e1`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004ad920..0x004ad936` | `FUN_00621810(unit, &out1, &out2)` | query unit state |
| `0x004ad937..0x004ad94c` | require `unit == 0` or `[unit+0x10] in {0, 3}`, and `out1 == 2` | filter mode 0/3 (or null) and out1 == 2 |
| `0x004ad94d..0x004ad968` | `v = unit_stat_value(unit, 0xc, 0)`, `FUN_004ad6e0(EAX=v, unit, 0xe1)`; `RET 4` | apply level stat with id 0xe1 |

## Verification

```sh
cd tools/emu
.venv/bin/python mon_unique_apply_e1.py --exe /path/to/game.exe --mutation-check
```
