# COLLISION: Client mod 17 slot 3 directional missile ring (`FUN_004ad8e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004ad8e0` (50 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ad8e0` | `client_mod17_missile_ring` | 50 bytes (`0x004ad8e0..0x004ad90f`), `__thiscall void(ECX=unit, flag)`, `RET 4`. Returns immediately if `flag == 0`, or if `unit != 0` and `[unit+0x10] == 3`. Otherwise calls `lvl = unit_stat_value(unit, 0xc, 0)`, computes arithmetic `lvl >> 1` (`SAR EAX, 1`), and calls `FUN_004ad6e0(EAX=lvl>>1, unit, 0xc3)` (`RET 8`). Verified by `tools/emu/client_mod17_missile_ring.py --mutation-check` | not ported |

## `FUN_004ad8e0` (`client_mod17_missile_ring`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004ad8e0..0x004ad8f5` | require `flag != 0` and (`unit == 0` or `[unit+0x10] != 3`) | gate on flag and non-mode-3 unit |
| `0x004ad8f6..0x004ad90f` | `eax = unit_stat_value(unit, 0xc, 0) >> 1`; `FUN_004ad6e0(EAX, unit, 0xc3)` | spawn directional ring for missile `0xc3` at half stat `0xc` |

## Verification

```sh
cd tools/emu
.venv/bin/python client_mod17_missile_ring.py --exe /path/to/game.exe --mutation-check
```
