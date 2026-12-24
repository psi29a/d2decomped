# Collision: unit state-edge reset (`FUN_004d9ad0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004d9ad0` (76 bytes; cited in
`docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004d9ad0` | `unit_state_edge_reset` | 76 bytes (`0x004d9ad0..0x004d9b1b`), custom `void(ESI=unit)`, `RET`. Calls `FUN_0046f000(unit)`. If `unit != 0`: returns immediately when `type == 0 && mode == 0x12`, or calls `FUN_00480e70(unit, 1)` when `type` is `0` or `1`. Then calls `FUN_00470610(unit, 1)`, `FUN_00624390(unit)`, zeroes `[unit+0x44]`, and calls `FUN_00620210(unit, 0)`. Verified by `tools/emu/unit_state_edge_reset.py --mutation-check` | not ported |

## `FUN_004d9ad0` (`unit_state_edge_reset`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004d9ad0..0x004d9ad6` | `FUN_0046f000(esi)` | pre-reset hook |
| `0x004d9ad7..0x004d9af9` | type/mode check; `type==0 && mode==0x12` returns; `type in (0,1)` calls `FUN_00480e70(esi, 1)` | player/monster overlay edge reset |
| `0x004d9afa..0x004d9b1b` | `FUN_00470610(esi, 1)`, `FUN_00624390(esi)`, `[esi+0x44]=0`, `FUN_00620210(esi, 0)` | clear animation-position field and finalize reset |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_state_edge_reset.py --exe /path/to/game.exe --mutation-check
```
