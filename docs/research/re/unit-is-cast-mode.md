# UNIT: Cast-mode predicate (`FUN_004d84c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004d84c0` (82 bytes, `UNIT/UNIT/?`; cited in
`collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004d84c0` | `unit_is_cast_mode` | 82 bytes (`0x004d84c0..0x004d8511`), custom register calling convention (`EAX=unit`), plain `RET`, leaf function. Returns `0` when `unit == 0`. Reads `type = [unit+0]` and `mode = [unit+0x10]`: returns `1` when `type == 0` (player) and `mode == 0x12`, or when `type == 1` (monster) and `mode == 0xe`; returns `0` otherwise. Verified by `tools/emu/unit_is_cast_mode.py --mutation-check` | not ported |

## `FUN_004d84c0` (`unit_is_cast_mode`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004d84c0..0x004d84d7` | test `EAX`; load `type = [EAX]` (or `6` if null); dispatch `0`, `1`, or return `0` | classify unit type |
| `0x004d84d8..0x004d84f4` | load `[EAX+0x10]`, return `1` iff `== 0xe` | check monster cast mode |
| `0x004d84f5..0x004d8511` | load `[EAX+0x10]`, return `1` iff `== 0x12` | check player cast mode |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_is_cast_mode.py --exe /path/to/game.exe --mutation-check
```
