# Collision: unit path coordinate apply (`FUN_0057f1f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0057f1f0` (76 bytes; cited in
`docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0057f1f0` | `unit_path_coords_apply` | 76 bytes (`0x0057f1f0..0x0057f23b`), `__fastcall(ECX=unit, EDX=ctx, a0, a1, a2)`, `RET 0x0c`. Aborts with fatal line `0x17c` and `exit(-1)` when `unit == 0`. Otherwise calls `FUN_00648ad0([ctx+0x2c], a1, a2)` and `FUN_0057f090(EAX=a0, stack0=unit)`. Verified by `tools/emu/unit_path_coords_apply.py --mutation-check` | not ported |

## `FUN_0057f1f0` (`unit_path_coords_apply`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0057f1f0..0x0057f21b` | `if !unit: fatal(0x17c); exit(-1)` | null-unit assertion |
| `0x0057f21c..0x0057f22c` | `FUN_00648ad0([ctx+0x2c], a1, a2)` | update path target coordinates |
| `0x0057f22d..0x0057f23b` | `FUN_0057f090(EAX=a0, unit); ret 0xc` | apply update to unit and return |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_path_coords_apply.py --exe /path/to/game.exe --mutation-check
```
