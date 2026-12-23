# Player: Check whether two units are in different acts (`FUN_00548ac0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00548ac0` (61 bytes; cited in
`docs/research/re/player-frontier.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00548ac0` | `units_in_different_acts` | 61 bytes (`0x00548ac0..0x00548afc`), `__fastcall int(ECX=unit1, EDX=unit2)`, `RET`, three callees (`unit_room`, `room_level_id`, `level_act_index`). Looks up the act byte (`AL`) for both units via `unit_room -> room_level_id -> level_act_index`, computes `ebx = (act1 != act2) ? 2 : 0`, then normalizes to a boolean (`test ebx, ebx; setne al`), returning `1` when the act bytes differ and `0` when equal. Verified by `tools/emu/units_in_different_acts.py --mutation-check` | not ported |

## `FUN_00548ac0` (`units_in_different_acts`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00548ac0..0x00548ad8` | `unit_room(ECX) -> room_level_id -> level_act_index; mov bl, al` | resolve unit1 act byte into BL |
| `0x00548ad9..0x00548ae9` | `unit_room(EDX) -> room_level_id -> level_act_index` | resolve unit2 act byte into AL |
| `0x00548aea..0x00548afc` | `sub bl, al; neg bl; sbb ebx, ebx; and ebx, 2; test ebx, ebx; setne al` | return 1 if act bytes differ, else 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python units_in_different_acts.py --exe /path/to/game.exe --mutation-check
```
