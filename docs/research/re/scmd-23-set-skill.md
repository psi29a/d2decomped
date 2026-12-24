# GAME: S2C 0x23 set-skill handler (`FUN_0045de10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045de10` (61 bytes, `GAME/GAME/SCmd.cpp`; cited in
`net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045de10` | `scmd_23_set_skill` | 61 bytes (`0x0045de10..0x0045de4c`), fastcall (`ECX=pkt`), plain `RET`, three callees (`client_unit_find`, `FUN_00643bc0`, `FUN_00643c50`). Reads `unit_id = [pkt+2]`, `hand = u8 [pkt+6]`, `skill = u16 [pkt+7]`, and `item_id = u32 [pkt+9]`. Looks up `unit = client_unit_find(unit_id, 0)` (type 0 = player); on null returns immediately. Otherwise calls `FUN_00643bc0(unit, skill, item_id)` when `hand != 0` (left hand) or `FUN_00643c50(unit, skill, item_id)` when `hand == 0` (right hand). Verified by `tools/emu/scmd_23_set_skill.py --mutation-check` | not ported |

## `FUN_0045de10` (`scmd_23_set_skill`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045de10..0x0045de29` | unpack `[pkt+2]`, `[pkt+7]`, `[pkt+9]`; `CALL client_unit_find(unit_id, 0)`; exit if null | resolve target player unit |
| `0x0045de2a..0x0045de3e` | test `byte [pkt+6]`; when nonzero `CALL 0x643bc0(unit, skill, item_id)` | assign left-hand active skill |
| `0x0045de3f..0x0045de4c` | when zero `CALL 0x643c50(unit, skill, item_id)`; `RET` | assign right-hand active skill |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_23_set_skill.py --exe /path/to/game.exe --mutation-check
```
